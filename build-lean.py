"""Build the bot-only userscript from reviewed core code and small lean modules."""
from pathlib import Path
import re
import runpy
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from english_only import english_only, leftovers
import diagnostics_vocabulary

base = Path(__file__).resolve().parent
runpy.run_path(str(base / 'build-wardrobe.py'))
original_path = base / 'vendor' / 'bot.js'
if not original_path.exists():
    original_path = base / 'bot.js'
original = original_path.read_text(encoding='utf-8-sig')

def section(start, end):
    assert original.count(start) == 1, start
    return original[original.index(start):original.index(end, original.index(start))].rstrip()

utils = section('const now =', '// ---------------------------------------------------------------------------\n// Settings:')
utils = utils.replace("prefix: 'sroAsistan:v7:'", "prefix: 'sroBotLean:v1:'")
geometry = section('const SECTOR =', '// ---------------------------------------------------------------------------\n// Worker hook.')
hook = section('const Hook =', '// ---------------------------------------------------------------------------\n// Display rewriters:')
# The game's asset worker builds any region's collision; route checks ask it for regions ahead (lean-route-check.js).
assert hook.count("  simUrl: '',\n") == 1 and hook.count("        if (name === 'sro-simulation') {\n") == 1
hook = hook.replace("  simUrl: '',\n", "  simUrl: '',\n  assetUrl: '',\n")
hook = hook.replace("        if (name === 'sro-simulation') {\n", "        if (name === 'sro-assets') Hook.assetUrl = String(url);\n        if (name === 'sro-simulation') {\n")
# Wardrobe rewrites only renderer copies; the mirror retains real items.
hook = hook.replace("          if (!(Hook.probe.passSelect && inner && inner.kind === 'select')) return undefined;", "          return undefined;")
sim_catch_old = "    Log.error('Veri işlenemedi: ' + (err && err.message ? err.message : err));\n"
assert hook.count(sim_catch_old) == 1
hook = hook.replace(sim_catch_old, "    Diag.error('simulation', err, 'data');\n    Diag.silently(() => Log.error('Veri işlenemedi: ' + (err && err.message ? err.message : err)));\n")
snapshot_call_old = "      World.onSnapshot(d.buffer);\n"
assert hook.count(snapshot_call_old) == 1
hook = hook.replace(snapshot_call_old, "      World.onSnapshot(d.snapshot && typeof d.snapshot === 'object' ? d.snapshot : d.buffer);\n")
world = section('const TRANSIENT_PHASES =', '// ---------------------------------------------------------------------------\n// Probe:')
snapshot_old = """  onSnapshot(buf) {
    if (!(buf instanceof ArrayBuffer) || buf.byteLength < 16) return;
    const sim = new DataView(buf).getFloat64(8, true);
    if (isNum(sim)) this.simOffset = sim - now();
  },
"""
assert world.count(snapshot_old) == 1
world = world.replace(snapshot_old, """  onSnapshot(snapshot) {
    let sim;
    if (snapshot instanceof ArrayBuffer) {
      if (snapshot.byteLength < 16) return;
      sim = new DataView(snapshot).getFloat64(8, true);
    } else if (snapshot && typeof snapshot === 'object' && typeof snapshot.timeMs === 'number') {
      sim = snapshot.timeMs;
    } else return;
    if (isNum(sim)) this.simOffset = sim - now();
  },
""")
gp_call_old = "          this.applyGameplay(ev.state);\n"
assert world.count(gp_call_old) == 1
world = world.replace(gp_call_old, "          this.applyGameplay(ev.state, !!ev.delta);\n")
gp_old = "  applyGameplay(state) {\n    const prev = this.gp;\n"
assert world.count(gp_old) == 1
world = world.replace(gp_old, "  applyGameplay(state, delta = false) {\n    const prev = this.gp;\n    const sent = state;\n    if (delta && prev) state = { ...prev, ...state };\n")
catalog_old = "    if (state.skillCatalog) this.rebuildCatalog(state.skillCatalog);\n"
assert world.count(catalog_old) == 1
world = world.replace(catalog_old, "    if (sent.skillCatalog) this.rebuildCatalog(sent.skillCatalog);\n")
display = section('const Display =', '// ---------------------------------------------------------------------------\n// World mirror:')
commands = section('const MIN_GAP =', '// ---------------------------------------------------------------------------\n// Assets.')
# Remove chat, GM actions, and companion item targeting from the compact command layer.
a = commands.index('  // opts (optional):')
b = commands.index('  action(id)', a)
commands = commands[:a] + '''  itemUse(slot) {
    const gp = World.gp;
    const item = gp?.inventory?.find(i => i.slot === slot);
    if (!item || gp.inventoryPending || World.isDead() || !this.spaced('item-use') || ItemType.useTarget(item.typeFlags)) return false;
    return this.raw({ kind: 'item-use', slot }, 'Use: ' + (item.name || item.refObjId));
  },

''' + commands[b:]
a = commands.index('  // The game update removed')
b = commands.index('  rebirth(choice)', a)
commands = commands[:a] + commands[b:]
commands = commands.replace("  chat: 1200,\n  'gm-command': 600,\n", '')
commands = commands.replace('    Log.cmd(text);', '    Log.command(command, text);')
commands = commands.replace('return now() - (this.last[kind] || 0) >= gap;', 'return now() - (this.last[kind] ?? -Infinity) >= gap;')
# A corpse-targeted row (DeadBody bit 128) may press on a dead target: the worker
# replaces the press gid with the selection intent the caster just set.
commands = commands.replace('if (!e || !World.isAlive(e)) return false;', 'if (!e || !World.isAlive(e) && !(info?.targets & 128)) return false;')
ticker = section('const Ticker =', '// ---- Potion ')
potion = section('const Potion =', '// Same rule as the client').replace("Stats.count('potions');", 'Stats.potion(item);')
combat = section('const Combat =', '// ---- Assist:')
combat = combat.replace('return Assets.skillMeta.get(id) || null;', 'return World.skill(id) || null;')
combat = combat.replace('return !m || !m.mp || m.mp <= me.mp;', 'return !m || (m.mp ?? 0) + Math.trunc(me.maxMp * (m.mpPercent ?? 0) / 100) <= me.mp;')
# Cleric blessings (Holy Spell, Body Blessing...) need a target but accept the caster: keep them up on yourself.
buff_old = "      if (info && info.targetRequired) continue;\n"
assert combat.count(buff_old) == 1
combat = combat.replace(buff_old, "      if (info && info.targetRequired && !(info.targets & 1)) continue;\n")
buff_cast_old = "      if (this.cast(id, 0)) {\n        this.buffCastAt.set(b.group, now());"
assert combat.count(buff_cast_old) == 1
combat = combat.replace(buff_cast_old, "      if (this.cast(id, info?.targetRequired ? World.localGid() : 0)) {\n        this.buffCastAt.set(b.group, now());")
# A normal attack replaces skills silently in the original loop. Record why each rotation skill was
# skipped so the panel and bug reports can say so, and stop false "silent rejection" blocks: a skill is only
# judged rejected after a newer game snapshot arrived and the cooldown still did not start.
fight_old = """      for (const entry of this.rotation(cls)) {
        const id = this.resolve(entry);
        if (!id || this.blocked(id) || !Cmd.canCast(id) || !this.mpOk(id, me)) continue;
        if (M.imbueBeforeAttack && this.imbue()) return;
        if (this.cast(id, target.gid)) return;
      }
    }"""
fight_new = """      for (const entry of this.rotation(cls)) {
        const id = this.resolve(entry);
        const why = !id ? 'unlearned' : this.blocked(id) ? 'blocked' : !Cmd.canCast(id) ? 'cooldown' : !this.mpOk(id, me) ? 'mp' : '';
        if (why) { skipped[why] = (skipped[why] || 0) + 1; continue; }
        if (M.imbueBeforeAttack && this.imbue()) return;
        if (this.cast(id, target.gid)) return;
        skipped.refused = (skipped.refused || 0) + 1;
      }
    } else skipped.lowMp = 1;"""
assert fight_old in combat
combat = combat.replace(fight_old, fight_new)
combat = combat.replace("    const lowMp = M.minMpPct && me.mpPct < M.minMpPct;\n", "    const lowMp = M.minMpPct && me.mpPct < M.minMpPct;\n    const skipped = {};\n", 1)
attack_old = "      if (Cmd.attack(target.gid)) this.lastAttackAt = now();"
assert attack_old in combat
combat = combat.replace(attack_old, """      if (M.imbueBeforeAttack && this.imbue()) return;
      if (Cmd.attack(target.gid)) {
        this.lastAttackAt = now();
        this.noteFallback(skipped, this.rotation(cls).length);
      }""")
silent_old = "    if (id === this.lastCastId && now() - this.lastCastAt < 1500 && World.cooldownLeft(id) <= 0 && !World.isCasting()) {"
assert silent_old in combat
combat = combat.replace(silent_old, "    if (id === this.lastCastId && now() - this.lastCastAt < 1500 && now() - this.lastCastAt > 700 && gid === this.lastCastGid && this.rejectionReady(id, gid) && World.gp !== this.lastCastState && World.cooldownLeft(id) <= 0 && !World.isCasting()) {")
send_old = "    this.lastCastId = id;\n    this.lastCastAt = now();"
assert send_old in combat
combat = combat.replace(send_old, "    this.lastCastId = id;\n    this.lastCastAt = now();\n    this.lastCastState = World.gp;\n    this.lastCastGid = gid;")
# Attack failures belong to the selected entity. A skill send also asks the
# native client to approach; no cooldown while outside reach is not a rejection.
combat = combat.replace("  blocked(id) {", """  failureKey(id, gid = 0) {
    return gid ? `${id}:${gid}` : id;
  },

  rejectionReady(id, gid) {
    if (!gid) return true;
    const skill = World.skill(id), target = World.ents.get(gid);
    return !!target && skill?.range > 0 && dist2D(World.pose(), target) <= skill.range &&
      World.gp.target === gid && !World.gp.targetPending && !World.gp.inventoryPending && !World.gp.pendingMoves;
  },

  blocked(id) {""")
combat = combat.replace("    const s = this.stuck.get(id);", """    const global = this.stuck.get(id);
    if (global && now() < global.until) return true;
    const s = this.stuck.get(this.failureKey(id, World.gp?.target));""", 1)
combat = combat.replace("  fail(id) {", "  fail(id, gid = id === this.lastCastId ? this.lastCastGid : 0) {")
combat = combat.replace("    const s = this.stuck.get(id) || { n: 0, until: 0 };", "    const key = this.failureKey(id, gid);\n    const s = this.stuck.get(key) || { n: 0, until: 0 };")
combat = combat.replace("    this.stuck.set(id, s);", "    this.stuck.set(this.failureKey(id, gid), s);")
combat = combat.replace("      const s = this.stuck.get(id) || { n: 0, until: 0, miss: 0 };", "      const s = this.stuck.get(this.failureKey(id, gid)) || { n: 0, until: 0, miss: 0 };")
combat = combat.replace("      if (c.caster === World.localGid()) this.stuck.delete(c.skill);", """      if (c.caster !== World.localGid()) return;
      this.stuck.delete(c.skill);
      for (const gid of [c.target, ...(c.results || []).map(r => r.target)]) {
        if (gid) this.stuck.delete(this.failureKey(c.skill, gid));
      }""")
combat = combat.replace("    this.lastCastId = id;", """    while (this.stuck.size > 256) this.stuck.delete(this.stuck.keys().next().value);
    this.lastCastId = id;""")
helper_old = "  // One step of fighting the given monster."
assert helper_old in combat
combat = combat.replace(helper_old, """  // Why the last normal attack replaced a skill (counts only: no names), for the panel and bug reports.
  fallback: null,
  noteFallback(skipped, size) {
    this.fallback = { at: now(), skipped: { ...skipped }, size };
    if (now() - (this.fallbackLogAt || 0) > 30000) {
      this.fallbackLogAt = now();
      Log.warn('Normal attack used instead of skills: ' + this.fallbackNote(true));
    }
  },
  fallbackNote(any = false) {
    const f = this.fallback;
    if (!f || !any && now() - f.at > 8000) return '';
    const names = { unlearned: 'not learned', blocked: 'paused after a server rejection', cooldown: 'cooling down', mp: 'not enough MP', refused: 'not sent', lowMp: 'MP below the minimum' };
    const parts = Object.entries(f.skipped).map(([k, n]) => (k === 'lowMp' ? '' : n + ' ') + names[k]);
    return f.size ? parts.join(', ') || 'no usable rotation skill' : 'no skills in the rotation for this monster class';
  },

""" + helper_old)
rotation_old = """  rotation(cls) {
    const M = Settings.profile.macro;
    const list = M.rotations[rotationKey(cls)] || [];
    if (!list.length && M.fallbackToNormal) return M.rotations.normal || [];
    return list;
  },"""
assert combat.count(rotation_old) == 1
combat = combat.replace(rotation_old, """  rotation(cls) {
    return Rotations.list(cls);
  },""")
assert combat.count('this.rotation(cls)') == 2
combat = combat.replace('this.rotation(cls)', 'this.rotation(Rotations.classOf(target))')
attackable = section('const isAttackableMob =', '// Automatic potion shopping.')
hunt = section('const Hunt =', '// Independent return command:') if '// Independent return command:' in original else section('const Hunt =', '// Independent return command using')
hunt = hunt.replace('    Assets.skills(this.knownSkillIds());', '')
hunt = hunt[:hunt.index('  lootAllowed(e) {')] + hunt[hunt.index('  playerCheck() {'):]
hunt = hunt[:hunt.index('  tick() {')] + hunt[hunt.index('  currentTarget() {'):]
hunt = hunt.replace("    this.state = 'start';", "    Loot.reset();\n    this.state = 'start';")
hunt = hunt.replace('    this.running = false;', '    Loot.suspend();\n    this.running = false;')
hunt = hunt.replace('if (Restock.trip && World.inWorld() && !World.isDead()) Cmd.move(World.pose());', 'if (World.inWorld() && !World.isDead()) Cmd.move(World.pose());')
stop_toast_old = "reason ? 'warn' : 'info', 3500);"
assert hunt.count(stop_toast_old) == 1
hunt = hunt.replace(stop_toast_old, "reason && !/^(stopped (by you|from outside)|walking back)/.test(reason) ? 'warn' : 'info', 3500);")
# Anti-KS with a scope: all monsters, or only normal and champion ones (a high-damage character still
# takes party/giant/elite/titan/unique monsters another player is fighting). One helper owns the
# choice, so the quest preference and the diagnostics count the same way as the hunt itself.
ks_old = "        if (H.avoidKs && sim - (World.hitByOthers.get(e.gid) ?? -Infinity) < 8000 && sim - (World.hitByUs.get(e.gid) ?? -Infinity) > 8000) continue;\n"
assert hunt.count(ks_old) == 1
hunt = hunt.replace(ks_old, "        if (this.ksAvoids(e, sim)) continue;\n")
ks_method_old = "  chooseTarget() {"
assert hunt.count(ks_method_old) == 1
hunt = hunt.replace(ks_method_old, """  ksAvoids(e, sim = World.simNow() ?? 0) {
    const H = this.cfg();
    if (!H.avoidKs) return false;
    if (H.avoidKsScope === 'minor') {
      const cls = monsterClass(e);
      if (cls !== 'normal' && cls !== 'champion') {
        // Big monsters stay fair game while the kill can still be won: below the HP cutoff the drop
        // already belongs to the other fighter (damage majority is out of reach), so the DPS goes
        // to a fresh target instead. Unknown HP never blocks a choice.
        const below = H.avoidKsBelow ?? 0;
        if (!(below > 0) || (cls !== 'giant' && cls !== 'party')) return false;
        const pct = World.hpPctOf(e);
        if (pct === null || pct > below) return false;
      }
    }
    return sim - (World.hitByOthers.get(e.gid) ?? -Infinity) < 8000 && sim - (World.hitByUs.get(e.gid) ?? -Infinity) > 8000;
  },

  chooseTarget() {""")
score_old = "      if (score < bestScore) {\n"
assert hunt.count(score_old) == 1
hunt = hunt.replace(score_old, "      score += this.preferredOffset(e, attacking) + this.classOffset(e, attacking);\n      if (score < bestScore) {\n")
restock = (base / 'restock.js').read_text(encoding='utf-8').split('  build() {')[0] + '};'
restock = restock.replace("    if (distance < t.best - 3) { t.best = distance; t.progressAt = now(); }", "    if (!t.lastPose || dist2D(t.lastPose, World.pose()) > 3) { t.lastPose = { ...World.pose() }; t.progressAt = now(); }")
restock = restock.replace("    if (World.isSitting()) {", "    const move = Navigation.next(t, dest, true);\n    if (move.error && !move.waiting) return this.fail(move.error);\n    if (move.waiting) return false;\n    if (World.isSitting()) {")
restock = restock.replace('Cmd.move(dest)', 'Cmd.move(move.point)')
walkback = (base / 'lean-walkback.js').read_text(encoding='utf-8')
# Keep only the original image-pack reader, not its skill/item/wardrobe catalogues.
icon_loader = section('function assetLoaderMain(self)', '\nconst Assets = {')
icon_loader = icon_loader[:icon_loader.index('  // ---- skillData.json')]
icon_loader = icon_loader.replace("const OWN_CACHE = 'sro-asistan-assets-v1';", "const OWN_CACHE = 'sro-lean-icons-v1';")
# The live game publishes SROPACK2 packs: same header layout as SROPACK1, but a member may be stored
# gzip-compressed (asset.stored = { length, encoding: 'gzip' }): it occupies stored.length bytes at its
# offset and decodes to asset.length bytes, which the loader then checks against the SHA-256 as before.
def loader_patch(old, new):
    global icon_loader
    assert icon_loader.count(old) == 1, old
    icon_loader = icon_loader.replace(old, new)
loader_patch("if (magic !== 'SROPACK1') throw", "if (magic !== 'SROPACK1' && magic !== 'SROPACK2') throw")
loader_patch("""        const start = 12 + len + asset.offset;
        if (start + asset.length <= pack.length) {
          const b = pack.slice(start, start + asset.length);""",
"""        const start = 12 + len + asset.offset, span = asset.stored ? asset.stored.length : asset.length;
        if (start + span <= pack.length) {
          let b = pack.slice(start, start + span);
          if (asset.stored) b = await gunzip(b);""")
loader_patch("""    const raw = await fetchBytes(asset.packPath, { range: [start, start + asset.length - 1], timeout: 45000 });
    stats.range++;
    return raw;""",
"""    const span = asset.stored ? asset.stored.length : asset.length;
    const raw = await fetchBytes(asset.packPath, { range: [start, start + span - 1], timeout: 45000 });
    stats.range++;
    if (!asset.stored) return raw;
    if (asset.stored.encoding !== 'gzip') throw fail('format', 'unknown pack member encoding: ' + asset.path);
    return gunzip(raw);""")
icon_loader += '''  self.onmessage = async e => {
    const msg = e.data || {};
    if (msg.op === 'init') { ORIGIN = String(msg.origin || ''); self.postMessage({ ready: true }); return; }
    try {
      const allowed = ['/assets/data/levelData.json', '/assets/data/cosPresentation.json', '/assets/data/skillData.json', '/assets/text/textdataname.en.json', '/assets/data/missionPresentation.json', '/assets/data/questData.json', '/assets/data/npcpos.json', '/assets/char/roster.json', '/assets/npc/manifest.json'];
      if (msg.op !== 'blob' && !(msg.op === 'json' && allowed.includes(msg.path))) throw fail('op', 'Unsupported asset request');
      const { bytes, mime } = await bytesOf(msg.path);
      const result = msg.op === 'json' ? JSON.parse(new TextDecoder().decode(bytes)) : new Blob([bytes], { type: mime || 'image/png' });
      self.postMessage({ id: msg.id, ok: true, result });
    } catch (e) { self.postMessage({ id: msg.id, ok: false, error: e.message, code: e.code }); }
  };
}'''
skin_source = section('const SKIN = {', '\nconst SKIN_SIZE =')
skin = __import__('json').loads(skin_source[len('const SKIN = '):].rstrip(';'))
skin_keys = ['f_lu','f_mu','f_ru','f_ls','f_rs','f_ld','f_md','f_rd',
             'ib_lu','ib_mu','ib_ru','ib_ls','ib_rs','ib_ld','ib_md','ib_rd',
             'tile_a','btn','btn_f','btn_p','btn_d','tab_on','tab_off','stab_on','stab_off',
             'chk_on','chk_off','scr_bar','scr_btn','scr_btn_f','close','close_f',
             'bar','bar_l','bar_r','bars','bars_l','bars_r','tw_normal','tw_champion',
             'tw_giant','tw_party','tw_elite','tw_unique','tw_titan','ic_attack','ic_recovery','ic_sit','ic_autoget']
seal_svg = (base / 'docs' / 'brand' / 'osb-mark-small.svg').read_bytes()
seal_uri = 'data:image/svg+xml;base64,' + __import__('base64').b64encode(seal_svg).decode('ascii')
skin = {k: skin[k] for k in skin_keys} | {'seal': seal_uri}
skin = 'const LEAN_SKIN = ' + __import__('json').dumps(skin, separators=(',', ':')) + ';'
skin += '\nconst LEAN_CSS = ' + __import__('json').dumps((base / 'lean-skin.css').read_text(encoding='utf-8')) + ';'
header = '''// ==UserScript==
// @name         OSB
// @namespace    https://github.com/corevider/osb
// @version      2.0.22
// @homepageURL  https://github.com/corevider/osb
// @supportURL   https://github.com/corevider/osb/issues
// @updateURL    https://raw.githubusercontent.com/corevider/osb/main/osb.meta.js
// @downloadURL  https://raw.githubusercontent.com/corevider/osb/main/osb.user.js
// @description  Combat, reliable looting, potions, restocking and walk-back in one compact panel.
// @author       Corevider and the contributors
// @license      GPL-2.0-or-later
// @icon         SEAL_ICON
// @match        https://opensro.online/play*
// @run-at       document-start
// @grant        none
// @sandbox      raw
// @inject-into  page
// @noframes
// ==/UserScript==

(function () {
'use strict';
const W = typeof unsafeWindow !== 'undefined' ? unsafeWindow : window;
if (W.__SRO_ASISTAN__ || W.__SRO_LEAN__) {
  console.warn('[OSB] Another SRO assistant is active. Disable it and reload to use OSB.');
  return;
}
const VERSION = '2.0.22';
const APP = { version: VERSION };
Object.defineProperty(W, '__SRO_LEAN__', { value: APP });
Object.defineProperty(W, '__SRO_ASISTAN__', { value: APP });
const T = (tr, en) => en ?? tr;
'''.replace('SEAL_ICON', seal_uri)
# Patch notes shown in the game after an update: notes/<version>.md, a "# title" line, "- " items, optional "> " note.
def release_notes():
    import re, json
    version = re.search(r"const VERSION = '([\d.]+)';", header).group(1)
    key = lambda v: tuple(int(x) for x in v.split('.'))
    releases = []
    for path in (base / 'notes').glob('*.md'):
        assert re.fullmatch(r'\d+\.\d+\.\d+', path.stem), 'notes file name is not a version: ' + path.name
        lines = [line.rstrip() for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
        assert lines and lines[0].startswith('# '), path.name + ' must start with "# title"'
        items = [line[2:] for line in lines[1:] if line.startswith('- ')]
        note = [line[2:] for line in lines[1:] if line.startswith('> ')]
        assert items and len(items) + len(note) == len(lines) - 1, path.name + ': every line after the title starts with "- " or "> "'
        releases.append({'version': path.stem, 'title': lines[0][2:], 'items': items, **({'note': ' '.join(note)} if note else {})})
    releases.sort(key=lambda r: key(r['version']), reverse=True)
    assert releases and releases[0]['version'] == version, 'write notes/' + version + '.md before building'
    return 'const RELEASE_NOTES = ' + json.dumps(releases[:8], ensure_ascii=False) + ';'
parts = [header, utils, (base / 'lean-settings.js').read_text(encoding='utf-8'), geometry,
         hook, display, world, commands, ticker, potion, attackable, combat, restock, hunt,
         (base / 'lean-area.js').read_text(encoding='utf-8'),
         (base / 'lean-clipper.js').read_text(encoding='utf-8'),
         (base / 'lean-clip-route.js').read_text(encoding='utf-8'),
         (base / 'lean-navigation.js').read_text(encoding='utf-8'),
         (base / 'lean-pursuit-navigation.js').read_text(encoding='utf-8'),
         (base / 'lean-navdata-index.js').read_text(encoding='utf-8'),
         (base / 'lean-route.js').read_text(encoding='utf-8'),
         (base / 'lean-route-check.js').read_text(encoding='utf-8'), walkback,
         (base / 'lean-loot.js').read_text(encoding='utf-8'),
         (base / 'lean-stats.js').read_text(encoding='utf-8'),
         (base / 'lean-party.js').read_text(encoding='utf-8'),
         (base / 'lean-resurrect.js').read_text(encoding='utf-8'),
         (base / 'lean-speed-scroll.js').read_text(encoding='utf-8'),
         (base / 'lean-repair-hammer.js').read_text(encoding='utf-8'),
         (base / 'lean-scrolls.js').read_text(encoding='utf-8'),
         (base / 'lean-towns-data.js').read_text(encoding='utf-8'),
         (base / 'lean-town.js').read_text(encoding='utf-8'),
         (base / 'lean-spawn-data.js').read_text(encoding='utf-8'),
         (base / 'lean-quest-data.js').read_text(encoding='utf-8'),
         (base / 'lean-quest.js').read_text(encoding='utf-8'),
         (base / 'lean-stall.js').read_text(encoding='utf-8'),
         (base / 'lean-sell-star.js').read_text(encoding='utf-8'),
         (base / 'lean-travel-data.js').read_text(encoding='utf-8'),
         (base / 'lean-travel.js').read_text(encoding='utf-8'),
         (base / 'lean-buff-gear.js').read_text(encoding='utf-8'),
         (base / 'lean-support.js').read_text(encoding='utf-8'),
         (base / 'lean-protect.js').read_text(encoding='utf-8'),
         (base / 'lean-trade.js').read_text(encoding='utf-8'),
         (base / 'lean-lure.js').read_text(encoding='utf-8'),
         (base / 'lean-search.js').read_text(encoding='utf-8'),
         (base / 'lean-controller.js').read_text(encoding='utf-8'),
         (base / 'lean-assist.js').read_text(encoding='utf-8'),
         (base / 'lean-pet.js').read_text(encoding='utf-8'),
         (base / 'lean-mall.js').read_text(encoding='utf-8'),
         (base / 'lean-leveling-data.js').read_text(encoding='utf-8'),
         (base / 'lean-builds-data.js').read_text(encoding='utf-8'),
         (base / 'lean-leveling.js').read_text(encoding='utf-8'),
         (base / 'lean-levelspot.js').read_text(encoding='utf-8'),
         (base / 'lean-antistuck.js').read_text(encoding='utf-8'),
         (base / 'lean-chase.js').read_text(encoding='utf-8'),
         (base / 'lean-trap.js').read_text(encoding='utf-8'),
         (base / 'lean-reconnect.js').read_text(encoding='utf-8'),
         (base / 'lean-autostart.js').read_text(encoding='utf-8'),
         (base / 'lean-mastery.js').read_text(encoding='utf-8'),
         (base / 'lean-statpoints.js').read_text(encoding='utf-8'),
         (base / 'lean-trace.js').read_text(encoding='utf-8'),
         (base / 'lean-unique-nests.js').read_text(encoding='utf-8'),
         (base / 'lean-unique.js').read_text(encoding='utf-8'),
         (base / 'lean-unique-state.js').read_text(encoding='utf-8'),
         (base / 'lean-unique-tracker.js').read_text(encoding='utf-8'),
         (base / 'lean-unique-list.js').read_text(encoding='utf-8'),
         (base / 'lean-emergency.js').read_text(encoding='utf-8'),
         (base / 'lean-safety.js').read_text(encoding='utf-8'),
         (base / 'lean-share.js').read_text(encoding='utf-8'),
         (base / 'lean-setup.js').read_text(encoding='utf-8'),
         (base / 'lean-pet-potion.js').read_text(encoding='utf-8'),
         skin, icon_loader, (base / 'lean-icons.js').read_text(encoding='utf-8'),
         (base / 'lean-skills.js').read_text(encoding='utf-8'),
         (base / 'lean-spirit.js').read_text(encoding='utf-8'),
         (base / 'lean-wardrobe-core.js').read_text(encoding='utf-8'),
         (base / 'lean-wardrobe.js').read_text(encoding='utf-8'),
         (base / 'lean-alchemy-data.js').read_text(encoding='utf-8'),
         (base / 'lean-alchemy.js').read_text(encoding='utf-8'),
         (base / 'lean-alchemy-buy.js').read_text(encoding='utf-8'),
         release_notes(), (base / 'lean-update.js').read_text(encoding='utf-8'),
         (base / 'lean-diagnostics.js').read_text(encoding='utf-8'),
         (base / 'lean-telemetry.js').read_text(encoding='utf-8'),
         (base / 'lean-diagnostics-upload.js').read_text(encoding='utf-8'),
         (base / 'lean-perf.js').read_text(encoding='utf-8'),
         (base / 'lean-reports.js').read_text(encoding='utf-8'),
         (base / 'lean-items.js').read_text(encoding='utf-8'),
         (base / 'lean-equip.js').read_text(encoding='utf-8'),
         (base / 'lean-map.js').read_text(encoding='utf-8'),
         (base / 'lean-render.js').read_text(encoding='utf-8'),
         (base / 'lean-ui.js').read_text(encoding='utf-8'),
         (base / 'lean-session.js').read_text(encoding='utf-8'),
         (base / 'lean-logging.js').read_text(encoding='utf-8'),
         (base / 'lean-log-messages.js').read_text(encoding='utf-8'),
         (base / 'lean-refusals.js').read_text(encoding='utf-8'),
         (base / 'lean-log-ui.js').read_text(encoding='utf-8'),
         (base / 'lean-boot.js').read_text(encoding='utf-8'), '})();\n']
output = '\n\n'.join(parts).replace('[SRO Asistan]', '[OSB]')
output = english_only(output)
left = leftovers(output)
assert not left, 'Turkish text left in the bot: ' + repr(left[:5])
vocabulary = diagnostics_vocabulary.build(output, diagnostics_vocabulary.version_of(output))
(base / diagnostics_vocabulary.FILE_NAME).write_text(diagnostics_vocabulary.text(vocabulary), encoding='utf-8', newline='\n')
output = diagnostics_vocabulary.embed(output, vocabulary)
(base / 'osb.user.js').write_text(output, encoding='utf-8', newline='\n')
(base / 'osb.meta.js').write_text(header[:header.index('// ==/UserScript==') + len('// ==/UserScript==')] + '\n', encoding='utf-8', newline='\n')
print(f'Built osb.user.js: {len(output.encode("utf-8")):,} bytes, {len(output.splitlines()):,} lines')
