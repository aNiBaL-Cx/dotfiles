import { View, div } from "gpui-kit";
import { v_flex, h_flex, Scrollbar, v_virtual_list } from "gpui-base";
import { spaces, panes, focused, exec, readTextFile, watchFolder, theme, settings, window } from "herdr";

// Changes since the branch left its base, across the ticket's worktrees in every sibling repo:
// <base>/<repo>/.worktrees/<name> also lists <base>/*/.worktrees/<name>.

function location() {
  const space = spaces().find((s) => s.active), f = focused();
  const pane = f?.pane ? panes().find(p => p.pane === f.pane) : null;
  const on = f?.pane === null ? (f.terminal?.includes("/") ? f.terminal.split("/")[0] : null) : space?.machine ?? null;
  return { cwd: pane?.cwd || f?.cwd || space?.folder, on };
}
const key = () => JSON.stringify(location());
// Reads write nothing under .git (no index refresh or lock, no fsmonitor cookie):
// the folder watch would see it, and every refresh would start the next one.
const READ = ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "diff.autoRefreshIndex=false"];
const countLines = (text) => text ? text.split("\n").length - Number(text.endsWith("\n")) : 0;

async function findRoots(cwd, on) {
  const top = await exec("git", ["rev-parse", "--show-toplevel"], { cwd, on });
  if (top.code !== 0) return [];
  const root = top.stdout.trim(), parts = root.split("/");
  if (parts.at(-2) !== ".worktrees") return [root];
  const script = 'for d in "$1"/*/.worktrees/"$2"; do [ -e "$d/.git" ] && echo "$d"; done; true';
  const ls = await exec("sh", ["-c", script, "sh", parts.slice(0, -3).join("/"), parts.at(-1)], { on });
  return [root, ...ls.stdout.split("\n").filter((r) => r && r !== root)];
}

// The merge base with origin's default branch; HEAD when there is no remote base.
async function branchBase(git) {
  const head = await git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"]);
  for (const ref of [head.code === 0 ? head.stdout.trim() : null, "origin/master", "origin/main"]) {
    if (!ref) continue;
    const mb = await git(["merge-base", ref, "HEAD"]);
    if (mb.code === 0) return mb.stdout.trim();
  }
  return "HEAD";
}

async function scan(root, on, repo) {
  const git = (args) => exec("git", [...READ, ...args], { cwd: root, on });
  const base = await branchBase(git);
  const [names, nums, untracked] = await Promise.all([
    git(["diff", base, "--name-status", "-z", "--no-renames"]),
    git(["diff", base, "--numstat", "-z", "--no-renames"]),
    git(["ls-files", "--others", "--exclude-standard", "-z"]),
  ]);
  for (const r of [names, nums, untracked]) if (r.code !== 0) throw new Error(`${repo}: ${r.stderr.trim()}`);
  const stats = {};
  for (const entry of nums.stdout.split("\0")) {
    const [a, d, ...parts] = entry.split("\t");
    if (parts.length) stats[parts.join("\t")] = { add: Number(a) || 0, del: Number(d) || 0, binary: a === "-" };
  }
  const files = [], n = names.stdout.split("\0");
  for (let i = 0; i + 1 < n.length; i += 2) {
    const s = n[i][0], path = n[i + 1];
    files.push({ root, repo, base, path, status: "ADU".includes(s) ? s : "M", fresh: false, ...(stats[path] ?? { add: 0, del: 0 }) });
  }
  for (const path of untracked.stdout.split("\0").filter(Boolean)) files.push({ root, repo, base, path, status: "A", fresh: true, add: 0, del: 0 });
  return files;
}

const wideGlyph = /[\p{Ideographic}\p{Emoji_Presentation}\p{Extended_Pictographic}ᄀ-ᅟ⺀-꓏가-힣︐-︙︰-﹯！-｠￠-￦]/gu;

function displayColumns(text) {
  let columns = text.length;
  for (const glyph of text.match(wideGlyph) ?? []) {
    if (glyph.length === 1) columns++;
  }
  return columns;
}

const rowHeight = size => Math.ceil(size * 1.8), charWidth = size => size * 0.64;
const untab = (text) => text.replace(/[^\t]*\t/g, (s) => s.slice(0, -1).padEnd((s.length - 1) - (s.length - 1) % 4 + 4));

function diffRows(lines) {
  let old = 0, next = 0;
  return lines.map((line) => {
    const match = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(line);
    if (match) { old = +match[1]; next = +match[2]; return { kind: "@", text: line }; }
    const kind = line[0];
    if (kind === "-") return { kind, number: old++, text: untab(line.slice(1)) || " " };
    if (kind === "+") return { kind, number: next++, text: untab(line.slice(1)) || " " };
    if (kind === " ") { old++; return { kind, number: next++, text: untab(line.slice(1)) || " " }; }
    return { kind: "", text: line };
  });
}

export default class FfChanges extends View {
  init(_props, cx) {
    this.files = []; this.rows = []; this.longest = 0; this.gutterChars = 4; this.roots = [];
    this.refresh(cx);
    cx.timer.every(500, cx => this.tick(cx));
  }

  tick(cx) {
    const ctx = this.ctx, now = Date.now();
    if (key() !== ctx?.key) return this.refresh(cx);
    if (window()?.active === false || ctx.loading) return;
    if ((ctx.dirty && now - ctx.doneAt >= ctx.gap) || now >= ctx.pollAt) this.refresh(cx);
  }

  watch(roots, ctx, cx) {
    if (ctx.on) return;
    roots.forEach((root, i) => cx.spawn(async () => {
      try {
        while (ctx === this.ctx) {
          ctx.watches[i] = watchFolder(root);
          if ((await ctx.watches[i]).length && ctx === this.ctx) ctx.dirty = true;
        }
      } catch { /* the poll still refreshes */ }
    }));
  }

  refresh(cx) {
    const { cwd, on } = location(), next = key();
    if (next !== this.ctx?.key) {
      this.ctx?.watches.forEach((w) => w?.cancel());
      this.ctx = { key: next, on, watches: [], doneAt: 0, gap: 2000, pollAt: 0 };
      this.files = []; this.roots = []; this.open = null; this.closed = false; this.error = null; this.note = null; this.limited = false;
      this.setLines([]);
    }
    const ctx = this.ctx, started = Date.now();
    ctx.dirty = false; ctx.loading = true; ctx.pollAt = started + 15000;
    cx.spawn(async (cx) => {
      try {
        if (!cwd) return;
        const roots = await findRoots(cwd, on);
        if (ctx !== this.ctx) return;
        if (!roots.length) { this.files = []; this.error = "Not a git repository"; return; }
        if (!ctx.watching) { ctx.watching = true; this.watch(roots, ctx, cx); }
        const multi = roots.length > 1;
        const lists = await Promise.all(roots.map((r) => scan(r, on, r.split("/").at(-3))));
        if (ctx !== this.ctx) return;
        const all = lists.flat().map((f) => ({ ...f, id: multi ? `${f.repo}/${f.path}` : f.path }));
        this.roots = roots; this.files = all.slice(0, 1000); this.limited = all.length > 1000; this.error = null;
        if (this.open && !this.files.some((f) => f.id === this.open)) { this.open = null; this.setLines([]); }
        if (!this.open && !this.closed && this.files.length) this.open = this.files[0].id;
        if (this.open) {
          try { await this.load(this.open, ctx); }
          catch { if (ctx === this.ctx) this.setLines(["Cannot preview this diff (too large or unreadable)"]); }
        }
      } catch (e) { if (ctx === this.ctx) this.error = String(e); }
      finally {
        // Slow repos refresh less often, so a busy folder watch cannot keep Git running.
        const took = Date.now() - started;
        ctx.loading = false; ctx.doneAt = Date.now(); ctx.gap = Math.max(2000, 3 * took); ctx.pollAt = ctx.doneAt + Math.max(15000, 5 * took);
        cx.notify();
      }
    });
  }

  async load(id, ctx) {
    const file = this.files.find((f) => f.id === id);
    if (!file) return;
    let lines;
    if (file.fresh) {
      const text = await readTextFile(`${file.root}/${file.path}`, { on: ctx.on }).catch(() => null);
      if (text === null) lines = ["Cannot preview this file (binary, too large, or unreadable)"];
      else if (text.includes("\0")) lines = ["Binary file · no text diff"];
      else {
        file.add = countLines(text);
        lines = [`@@ -0,0 +1,${file.add} @@`, ...text.slice(0, 400000).replace(/\n$/, "").split("\n").slice(0, 1500).map(l => `+${l}`)];
      }
    } else {
      const r = await exec("git", [...READ, "diff", file.base, "--no-ext-diff", "--no-textconv", "--no-color", "--", file.path], { cwd: file.root, on: ctx.on });
      if (r.code !== 0) throw new Error(r.stderr);
      const all = r.stdout.replace(/\n$/, "").split("\n"), first = all.findIndex((l) => l.startsWith("@@"));
      lines = first < 0 ? [file.binary ? "Binary file changed" : "No text diff available"] : all.slice(first);
    }
    if (ctx === this.ctx && this.open === id) this.setLines(lines.slice(0, 1500).map(line => line.length > 4000 ? line.slice(0, 4000) + "… (line truncated)" : line));
  }

  setLines(lines) {
    this.rows = diffRows(lines);
    this.longest = Math.max(0, ...this.rows.map(row => displayColumns(row.text)));
    this.gutterChars = Math.max(4, String(Math.max(0, ...this.rows.map(row => row.number ?? 0))).length);
  }

  pick(id, cx) {
    this.open = this.open === id ? null : id; this.setLines([]); this.note = null;
    this.closed = !this.open;
    const ctx = this.ctx;
    if (this.open) cx.spawn(async (cx) => {
      try { await this.load(id, ctx); }
      catch (e) { if (ctx === this.ctx && this.open === id) this.note = `Cannot preview this diff (too large or unreadable): ${e}`; }
      cx.notify();
    });
    cx.notify();
  }

  gutter(size) { return Math.ceil(this.gutterChars * charWidth(size)) + 2; }

  diffRow({ kind, number, text }, t, size) {
    const height = rowHeight(size);
    if (kind === "@") return div().w_full().px(12).h(height).flex_none().truncate().bg(t.raised).text_color(t.dim).child(text);
    return h_flex().w_full().h(height).flex_none().gap(10).when(kind === "+", (e) => e.bg(t.ansi2 + "18")).when(kind === "-", (e) => e.bg(t.ansi1 + "18"))
      .child(div().w(this.gutter(size)).flex_none().text_right().text_color(t.dim).child(number === undefined ? "" : String(number)))
      .child(div().flex_1().min_w(0).truncate().child(text));
  }

  render(cx) {
    if (key() !== this.ctx?.key) this.refresh(cx);
    const t = theme(), size = settings().font_size, add = this.files.reduce((n, f) => n + f.add, 0), del = this.files.reduce((n, f) => n + f.del, 0);
    const loading = this.ctx?.loading;
    return v_flex().id("changes").size_full().min_h(0).rounded(10).overflow_hidden().bg(t.background).border_1().border_color(t.border).text_color(t.foreground).text_size(13)
      .child(h_flex().h(42).flex_none().px(14).gap(8).items_center().border_b(1).border_color(t.border)
        .child(div().font_semibold().child("Branch changes"))
        .child(div().px(5).py(1).rounded(4).border_1().border_color(t.border).text_size(10).text_color(t.muted).child(`${this.files.length} files`))
        .when(this.roots.length > 1, (e) => e.child(div().px(5).py(1).rounded(4).border_1().border_color(t.border).text_size(10).text_color(t.muted).child(`${this.roots.length} repos`)))
        .child(div().flex_1()).child(div().text_size(11).text_color(t.ansi2).child(`+${add}`)).child(div().text_size(11).text_color(t.ansi1).child(`−${del}`)))
      .child(div().flex_1().min_h(44).max_h(this.files.length * 28 + 12).relative().border_b(1).border_color(t.border)
        .child(v_flex().id("changes-list").absolute().inset_0().overflow_y_scroll().p(6).children(this.files.map((f) => {
        const parts = f.id.split("/"), name = parts.pop();
        return h_flex().id(`change-${f.id}`).h(28).flex_none().px(8).gap(8).items_center().rounded(7).cursor_pointer().when(this.open === f.id, (e) => e.bg(t.selected)).hover((s) => s.bg(t.hover)).on_click((_e, cx) => this.pick(f.id, cx))
          .child(div().w(14).text_size(11).text_color(f.status === "A" ? t.ansi2 : f.status === "D" ? t.ansi1 : f.status === "U" ? t.ansi1 : t.blocked).child(f.status))
          .child(h_flex().flex_1().min_w(0).child(div().text_color(t.dim).truncate().child(parts.length ? parts.join("/") + "/" : "")).child(div().max_w(260).min_w(0).truncate().child(name)))
          .when(f.add > 0, (e) => e.child(div().text_size(11).text_color(t.ansi2).child(`+${f.add}`))).when(f.del > 0, (e) => e.child(div().text_size(11).text_color(t.ansi1).child(`−${f.del}`)));
      })).when(!this.files.length, (e) => e.child(div().p(8).text_color(t.dim).child(this.error || (loading ? "Loading changes…" : this.roots.length ? "No changes since the base branch" : "No folder")))))
        .child(Scrollbar.vertical("changes-list").absolute().inset_0()))
      .when(this.limited, el => el.child(div().px(12).py(4).text_size(11).text_color(t.dim).child("Showing the first 1,000 changed files")))
      .child(div().flex_1().min_h(0).relative().font_family(settings().font_family ?? "JetBrains Mono").text_size(size)
        .child(div().id("changes-diff-x").size_full().overflow_x_scrollbar()
          .child(div().w_full().min_w(Math.max(300, this.longest * charWidth(size) + this.gutter(size) + 20)).h_full().child(v_virtual_list("changes-diff", this.rows.length, rowHeight(size), (i) => String(i),
            (range) => this.rows.slice(range.start, range.end).map((row) => this.diffRow(row, t, size))).size_full())))
        .child(Scrollbar.vertical("changes-diff").viewport_from_layout().absolute().inset_0())
        .when(!this.open && this.files.length > 0, (e) => e.child(div().absolute().top(6).px(12).text_size(11).text_color(t.dim).child("Select a file to view its changes"))))
      .when(Boolean(this.note), (e) => e.child(div().px(10).pb(8).text_size(11).text_color(t.ansi1).child(this.note)));
  }
}
