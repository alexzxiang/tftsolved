"""What a pro would expect the line finder to say, on boards anyone could enter. Each check is a judgement call written
down so a change that breaks it is noticed; the measured behaviour across thousands of sampled boards is in
tools/eval_lines.py eval.

    python3 -I tests/test_scenarios.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "engine"), str(ROOT / "tools")]
import linefinder as L  # noqa: E402
from plans import pbe_comps  # noqa: E402
from unlocks import load_set  # noqa: E402

S = load_set("TFTSet19")
if not pbe_comps(S) or not L.odds_calibration():
    print("skip: needs MetaTFT PBE data and tools/eval_lines.py fit")
    sys.exit()
AP = ["Needlessly Large Rod", "Needlessly Large Rod", "Tear of the Goddess", "Tear of the Goddess"]
AD = ["B.F. Sword", "Sparring Gloves", "Recurve Bow", "B.F. Sword"]


def run(units=(), items=()):
    us = [{"unit": u.split(":")[0], "stars": int(u.split(":")[1]) if ":" in u else 1} for u in units]
    r = L.find(S, {"units": us, "items": list(items)})
    r["by"] = {c["name"]: c for c in r["comps"]}
    r["real"] = [c["name"] for c in r["comps"] if c["reachable"]]
    return r


def top(r):
    return r["suggested"][0]


def shown(r):
    """Suggested lines and the variants listed on their cards (same units, another carry)."""
    return [x for n in r["suggested"] for x in [n] + (r["by"][n].get("variants") or [])]


# openers lead to their comp family
# (2026-12-22: Juggernaut Ashe opens the same Ziggs + Lulu at a better place, 4.17 to Hyperpop's 4.59, so it goes first)
zl = run(["Ziggs", "Lulu"])
assert "Hyperpop Kobuko" in zl["real"] and "Hyperpop Kobuko" in shown(zl), zl["suggested"]
assert all(any({"Ziggs", "Lulu"} <= set(e["units"]) for e in zl["by"][n]["openers"]) for n in zl["real"]), zl["real"]
# (a short list is padded with a stretch line: K/DA openers also lead to fast-9 Gu Feng on MetaTFT, which is fine)
kda_open = run(["Neeko", "Gragas", "Evelynn"])
# the K/DA opener leads to K/DA first; another realistic line must open with these units on its MetaTFT boards
# (2026-11-28: Gu Feng Xayah and Choreographer Ahri players often open Lillia / Neeko / Gragas / Evelynn)
# (realistic lines rank by expected place: Gu Feng Xayah's 4.39 can sit above K/DA's 4.44, so K/DA is the likeliest
# realistic line and on the strip, not necessarily first)
likeliest = max((n for n in kda_open["real"]), key=lambda n: kda_open["by"][n]["odds"])
assert likeliest.startswith("K/DA") and any(n.startswith("K/DA") for n in shown(kda_open)), (likeliest, shown(kda_open))
# (2026-12-22: Renegade Qiyana, 4.21 to K/DA's 5.55, plays Gragas and Evelynn to the end: two of the three are enough)
assert all(n.startswith("K/DA") or len(kda_open["by"][n]["pivot"]["keep"] + kda_open["by"][n]["pivot"]["opener"]) >= 2
           for n in shown(kda_open) if kda_open["by"][n]["reachable"])
# (2026-11-28: small boards get the wider per-size cut-off, so this opener shows Jazz Kayle too, the same carry at a
# better expected place; Pentakill stays the likeliest line and on the strip)
penta = run(["Olaf", "Annie", "Karthus"])
assert max(penta["real"], key=lambda n: penta["by"][n]["odds"]).startswith("Pentakill") \
    and any(n.startswith("Pentakill") for n in shown(penta)), penta["suggested"]
assert run(["Kayn", "Illaoi"])["suggested"] == run(["Illaoi", "Kayn"])["suggested"]      # input order never flips the lines

# a 2-star 2-cost is tempo, not a reroll commitment: Renekton 2-star with Zoe and Annie isn't sent to a Renekton reroll
assert "Renekton" not in top(run(["Renekton:2", "Zoe", "Annie"]))
# Jax and Annie 2-stars with Elise and Yunara: the strong line that keeps Elise and Yunara, not the D-tier Annie reroll
ja = run(["Jax:2", "Annie:2", "Elise", "Yunara"])
assert ja["by"][top(ja)]["tier"] not in ("C", "D"), ja["suggested"]

# a full late board is that comp, and a late board isn't marked down for early tempo (measured on openers only)
kda = run(["Akali (K/DA)", "Ahri", "Leona", "Kai'Sa:2", "Evelynn", "Gragas", "Lillia", "Neeko"], ["Infinity Edge", "Last Whisper"])
assert "K/DA Leona" in shown(kda) and all(n.startswith("K/DA") for n in shown(kda)), shown(kda)
assert all(c["gains"]["tempo"] == 0 for c in kda["comps"])
assert "Rock Vayne" in shown(run(["Vayne", "Yorick", "Pyke", "Locke", "Swain", "Camille", "Olaf"]))

# many units: only a few lines are realistic, never every comp
many = run(["Ziggs", "Neeko", "Olaf", "Kayn", "Jinx", "Graves", "Yuumi", "Pyke"])
assert len(many["real"]) <= 8 < len(many["comps"]) and len(many["suggested"]) <= L.SUGGESTIONS, len(many["real"])
# adding units of one comp narrows the lines, it doesn't widen them
sizes = [len(run(["Ziggs", "Lulu", "Swain", "Kobuko", "Teemo", "Tristana"][:k])["real"]) for k in (2, 4, 6)]
assert sizes[0] >= sizes[1] >= sizes[2] >= 1, sizes

# a 2-star Baron (7-cost) on a mixed board: a line that plays Baron is offered, first
baron = run(["Mel", "Galio:2", "Shyvana", "Yone:2", "Yasuo", "Locke:2", "Braum", "Baron Nashor:2"])
assert "Baron Nashor" in baron["by"][top(baron)]["units"], baron["suggested"]

# components steer: AP components fit comps with AP carries better than AD-carry comps, and AD the other way round
_, build = L.recipes()
plans = {p["id"][4:]: p for p in L.pbe_plans(S)}


def carry_kind(r, name):
    return L.main_damage(plans[name], name)


for comps_, want in ((AP, "AP"), (AD, "AD")):
    r = run(items=comps_)
    kinds = {n: carry_kind(r, n) for n in r["by"]}
    mine = [r["by"][n]["gains"]["items"] for n, k in kinds.items() if k == want]
    other = [r["by"][n]["gains"]["items"] for n, k in kinds.items() if k == L.OFF[want]]
    # ahead, not by much: many AP carries' best-in-slot items are hybrid recipes built from AD components
    # (Guinsoo's = Bow + Rod, Jeweled Gauntlet = Gloves + Rod, Shojin = Sword + Tear), and an AP-led comp with an AD
    # second carry (K/DA: Ahri with Kai'Sa) has a home for AD items, so only comps with no carry of that type pay
    assert sum(mine) / len(mine) > sum(other) / len(other) + 0.01, (want, sum(mine) / len(mine), sum(other) / len(other))
# the same opener with AP vs AD components: an AP carry's line (Malzahar: Rabadon's, Gauntlet) gains more from the AP
# set, an AD carry's (Viego) from the AD set. (Karthus is no test: his Gauntlet / Shojin / Flail need Gloves and Swords.)
pk_ap, pk_ad = run(["Olaf", "Annie", "Karthus"], AP), run(["Olaf", "Annie", "Karthus"], AD)
g = lambda r, n: r["by"][n]["gains"]["items"]                          # noqa: E731
assert g(pk_ap, "Prodigy Malzahar") > g(pk_ad, "Prodigy Malzahar") and g(pk_ad, "Slayer Viego") > g(pk_ap, "Slayer Viego")
# a component pair that builds the carry's best-in-slot item is worth more than one that builds nothing
assert run(items=["Recurve Bow", "Needlessly Large Rod"])["by"]["Hyperpop Kobuko"]["gains"]["items"] > 0   # Ziggs's Guinsoo's
# availability: Seraphine unlocks only by rerolling before 2-4, so a 5-unit board without her is past the window; a
# 2-unit opener isn't (no 2026-11-28 comp plays her, so the rule is checked on a comp that needs her)
sera = {"name": "Seraphine line", "units": ["Seraphine", "Ziggs", "Lulu"]}
late = [{"unit": u, "stars": 1, "items": []} for u in ("Ziggs", "Lulu", "Swain", "Kobuko", "Teemo")]
assert any(a["unit"] == "Seraphine" and a["status"] == "closed" for a in L.availability(S, sera, late))
assert not any(a["status"] == "closed" for a in L.availability(S, sera, late[:2]))
# a 2-star Ziggs holding an item has Kobuko's unlock ready; going Hyperpop costs gold, staying in it costs less
zig = L.find(S, {"units": [{"unit": "Ziggs", "stars": 2, "items": ["Guinsoo's Rageblade"]}, {"unit": "Lulu", "stars": 1}]})
zb = {c["name"]: c for c in zig["comps"]}
assert any(a["unit"] == "Kobuko" and a["status"] == "ready" for a in zb["Hyperpop Kobuko"]["availability"])
assert zb["Hyperpop Kobuko"]["pivot_cost"]["gold"] < zb["Pentakill Mordekaiser Yorick"]["pivot_cost"]["gold"] + 40

# augments: a hero augment is worth most where the hero is the itemised carry, a trait augment where the trait goes deep
tib = L.find(S, {"units": [{"unit": "Annie", "stars": 1}], "augments": ["Tibbers! I Can't See the Stage"]})
tb = {c["name"]: c["gains"]["augments"] for c in tib["comps"]}
assert tb["Tibbers! I Can't See the Stage"] > tb["Pentakill Mordekaiser Yorick"] + 0.3, (tb["Tibbers! I Can't See the Stage"], tb["Pentakill Mordekaiser Yorick"])
pk = {c["name"]: c["gains"]["augments"] for c in L.find(S, {"augments": ["Gathering Storm"]})["comps"]}
assert pk["Pentakill Mordekaiser Yorick"] > pk["Slayer Viego"] + 0.2, (pk["Pentakill Mordekaiser Yorick"], pk["Slayer Viego"])
# special items: an artifact leads to comps that play one of its usual holders (MetaTFT), an emblem to comps that run
# its trait, a radiant to comps whose carry deals its damage type
holders = set(L.meta.artifacts(S["set"])["Lich Bane"]["holders"])
lich = run(items=["Lich Bane"])
assert lich["suggested"] and all(holders & set(lich["by"][n]["units"]) for n in lich["suggested"]), lich["suggested"]
# a comp that plays a usual holder gains more than any comp that doesn't (2026-11-28: Yuumi joined Lich Bane's holders,
# so Jazz Jinx now has one)
art = {n: c["gains"]["artifacts"] for n, c in lich["by"].items()}
with_h = [n for n in art if holders & set(lich["by"][n]["units"])]
assert with_h and min(art[n] for n in with_h) > max(art[n] for n in art if n not in with_h), sorted(art.items(), key=lambda kv: kv[1])
for emblem, trait in (("Pentakill Emblem", "Pentakill"), ("K/DA Emblem", "K/DA"), ("Hyperpop Emblem", "Hyperpop")):
    r = run(items=[emblem])
    # at the comp's star levels: K/DA counts stars, so two 2-star K/DA units already run it
    active = lambda n: trait in L.trait_tiers(S, [{"unit": u, "stars": plans[n]["stars"].get(u, 1)} for u in r["by"][n]["units"]])
    assert r["suggested"] and all(active(n) for n in r["suggested"]), (emblem, r["suggested"])
    # and on a mixed board it moves the trait's comps ahead of ones where it would sit dead
kda_e = run(["Gragas", "Neeko", "Jinx", "Shyvana"], ["K/DA Emblem"])
# (it moves them, it doesn't force them: 2026-11-28's Jazz Jinx, 3.57, stays first with its emblem dead at -0.21)
eg = lambda n: kda_e["by"][n]["gains"]["emblems"]                        # noqa: E731
assert eg("Gu Feng Xayah Jinx") < 0 and all(eg(n) > eg("Gu Feng Xayah Jinx") for n in ("K/DA Leona",))
for radiant, want in (("Radiant Rabadon's Deathcap", "AP"), ("Radiant Infinity Edge", "AD")):
    r = run(items=[radiant])
    kinds = {n: carry_kind(r, n) for n in r["by"]}
    mine = [r["by"][n]["gains"]["artifacts"] for n, k in kinds.items() if k == want]
    other = [r["by"][n]["gains"]["artifacts"] for n, k in kinds.items() if k == L.OFF[want]]
    assert sum(mine) / len(mine) > sum(other) / len(other), (radiant, sum(mine) / len(mine), sum(other) / len(other))
# a settled board (3-star Kobuko and Ziggs) isn't padded with lines its units rule out: only lines the odds allow or
# that carry its 3-stars (an unitemised 2-star Shyvana is frontline, not a reason to go Frontman Shyvana)
done = run(["Kobuko:3", "Ziggs:3", "Teemo:2", "Lulu:2", "Shyvana:2", "Swain:2", "Tristana"])
best_odds = max(c["odds"] for c in done["comps"])
assert all(done["by"][n]["odds"] >= L.odds_calibration().get("tau_stretch", 0) * best_odds - 1e-4 or done["by"][n]["anchors"]
           for n in done["suggested"]) and all(n.startswith("Hyperpop") for n in done["suggested"]), done["suggested"]
# your carry anchors its lines: a 3-star Vayne on a board of filler still gets the Vayne comps, a 2-star Jinx holding
# Rageblade and Kraken gets a Jinx comp, a 3-star Annie an Annie comp
vay = run(["Vayne:3", "Zac", "Graves", "Lulu", "Shyvana", "Galio"])
assert "Rock Vayne" in shown(vay) and all(vay["by"][n]["anchors"][0]["unit"] == "Vayne" for n in vay["suggested"]), vay["suggested"]
jinx = L.find(S, {"units": [{"unit": "Jinx", "stars": 2, "items": ["Guinsoo's Rageblade", "Kraken's Fury"]}] +
                  [{"unit": x, "stars": 1} for x in ("Braum", "Vi", "Zoe", "Galio")]})
first = next(c for c in jinx["comps"] if c["name"] == jinx["suggested"][0])
assert first["carries"][0] == "Jinx" and first["anchors"][0]["unit"] == "Jinx", jinx["suggested"]   # a line Jinx carries
ann = run(["Annie:3", "Tibbers", "Jax", "Vi", "Shyvana", "Graves"])
# a 3-star Annie with Tibbers: a line that plays both comes first; the Tibbers hero-augment line waits for its augment
assert shown(ann) and {"Annie", "Tibbers"} <= set(ann["by"][top(ann)]["units"]), shown(ann)
assert "Tibbers! I Can't See the Stage" not in shown(ann) and ann["by"]["Tibbers! I Can't See the Stage"]["needs"]
# 1-star filler anchors nothing
assert not any(c["anchors"] for c in many["comps"])
# tempo (HP at 4-1, planning / review): with low HP the line that rolls now gains on the one that spikes at 5-2; with
# high HP the greedier line catches up -- Hyperpop Kobuko (rolls 4-1) vs Ionic Spark Jinx (rolls 5-3 on 2026-11-28)
duel = ["Ziggs:2", "Lulu:2", "Kobuko", "Jinx", "Shyvana", "Gwen", "Aurora"]
gap = {}
for hp in (20, 90):
    r = L.find(S, {"units": [{"unit": u.split(":")[0], "stars": int(u.split(":")[1]) if ":" in u else 1} for u in duel], "stage": "4-1", "hp": hp})
    by = {c["name"]: c for c in r["comps"]}
    gap[hp] = by["Ionic Spark Jinx"]["adjusted_place"] - by["Hyperpop Kobuko"]["adjusted_place"]
    assert L.power._rnd(by["Ionic Spark Jinx"]["tempo_note"]["online"]) > L.power._rnd(by["Hyperpop Kobuko"]["tempo_note"]["online"])
assert gap[20] > gap[90], gap
# and two lines from one Gragas / Evelynn board swap order: at 20 HP Renegade Qiyana (rolls 3-2), at 90 HP the Gu Feng
# Xayah fast 9 (rolls 5-2)
gf = ["Neeko:2", "Gragas:2", "Evelynn", "Xayah", "Wukong", "Janna", "Leona"]
order = {}
for hp in (20, 90):
    r = L.find(S, {"units": [{"unit": u.split(":")[0], "stars": int(u.split(":")[1]) if ":" in u else 1} for u in gf], "stage": "4-1", "hp": hp})
    by = {c["name"]: c["adjusted_place"] for c in r["comps"]}
    order[hp] = by["Renegade Qiyana"] < by["Gu Feng Xayah"]
assert order[20] and not order[90], order
print("scenarios ok")
