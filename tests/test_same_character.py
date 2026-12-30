"""آزمونِ «همان شخصیت در همهٔ صحنه‌ها»: جملهٔ ظاهر در پرامپتِ همهٔ نماها (agents/cast.py)، پیدا کردنِ عکسِ آماده و ساختن از روی آن (production/same_person.py)، و گرافِ FLUX.2 klein."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from instai.agents import cast
from instai.production import same_person

LOOK = "a cheerful cartoon man in his forties with swept-back black hair, a neat black moustache, bare head, a pink shirt, a green gardening apron, dark trousers and brown shoes"
CAT = "a small orange cartoon cat with white paws, a short tail and a blue collar with a bell"


def board() -> dict:
    """استوری‌بوردی مثلِ همانی که مدل نوشت: ظاهر فقط در نمای اول، بعد فقط نام."""
    prompts = ["A cheerful cartoon man, 'agha mortaza', with a neatly trimmed mustache, waves hello in a garden.",
               "Agha Mortaza, animated with excitement, points to a row of potted plants. A greenhouse behind.",
               "Close-up of dry potting soil in a terracotta pot.",
               "A vibrant flower in a pot, with Agha Mortaza smiling in the background and a cat asleep.",
               "The cat sits next to the pot."]
    return {"scenes": [{"title": "a", "shots": [{"image_prompt": p, "technique": "puppet_2d", "speaker": "آقا مرتضی"} for p in prompts[:3]]},
                       {"title": "b", "shots": [{"image_prompt": p, "technique": "puppet_2d"} for p in prompts[3:]]}]}


PEOPLE = [{"name": "آقا مرتضی", "called": ["Agha Mortaza", "agha mortaza"], "short": "the man", "look": LOOK + ".", "shots": [1, 2, 4]},
          {"name": "گربه", "called": [], "short": "the cat", "look": CAT, "shots": [4, 5, 99]},
          {"name": "رهگذر", "called": [], "short": "the woman", "look": "a tall woman with a long gray coat and a black headscarf", "shots": [3]}]


def test_every_picture_of_a_character_says_the_same_look_and_never_the_name():
    """آزمون: ظاهر در همهٔ نماهای شخصیت یک جمله است، نام بیرون می‌رود، نمای بی‌آدم دست نمی‌خورد و کسی که یک بار دیده شده شخصیت نمی‌شود."""
    sb = board()
    kept = cast.apply(sb, PEOPLE)
    p = [s["image_prompt"] for sc in sb["scenes"] for s in sc["shots"]]
    assert [c["name"] for c in kept] == ["آقا مرتضی", "گربه"] and kept[1]["shots"] == [4, 5]
    assert all(p[i].startswith(f"Main character: {LOOK}. ") for i in (0, 1, 3)) and f"Second character: {CAT}. " in p[3] and p[4].startswith(f"Main character: {CAT}. ")
    assert not any("ortaza" in x for x in p) and p[2] == "Close-up of dry potting soil in a terracotta pot."
    assert "The man, animated with excitement, points" in p[1] and "A cheerful cartoon man, with a neatly" in p[0] and "with the man smiling" in p[3]
    assert sb["scenes"][0]["characters"] == ["آقا مرتضی"] and sb["scenes"][1]["characters"] == ["آقا مرتضی", "گربه"]


@pytest.mark.parametrize("said, wanted", [
    ("A cheerful Agha Mortaza, a middle-aged man, stands in a garden.", "A cheerful man, a middle-aged man, stands in a garden."),
    ("Close-up of Agha Mortaza's hand digging into dry soil.", "Close-up of the man's hand digging into dry soil."),
    ("The garden and Agha Mortaza in the sun.", "The garden and the man in the sun."),
    ("'Agha Mortaza' waves.", "The man waves.")])
def test_the_sentence_stays_good_english_without_the_name(said, wanted):
    """آزمون: بعد از برداشتنِ نام، صفت و مالکیت درست می‌ماند."""
    assert cast.write_in(said, [(LOOK, ["Agha Mortaza"], "the man")]) == f"Main character: {LOOK}. {wanted}"


def test_a_known_look_wins_and_a_useless_look_is_left_out():
    """آزمون: ظاهرِ ثبت‌شدهٔ قسمت‌های قبل بر حرفِ تازهٔ مدل مقدم است (حتی با یک نما)؛ ظاهرِ فارسی، کوتاه یا بی حرفِ تعریف پذیرفته نمی‌شود."""
    sb = board()
    kept = cast.apply(sb, [{"name": "گربه", "look": "a black cat with green eyes and long fur", "shots": [5]}], {"گربه": CAT})
    assert [c["look"] for c in kept] == [CAT] and CAT in sb["scenes"][1]["shots"][1]["image_prompt"]
    assert cast.clean_look("a man") == "" and cast.clean_look("مردی با سبیلِ سیاه و پیش‌بندِ سبز و کفش") == "" and cast.clean_look("Agha Mortaza with a black moustache and an apron") == ""
    assert "." not in cast.clean_look("a man with 1.5 m of hair, a red hat. And a long coat.")


def shot(pk, prompt, technique="still_kenburns"):
    """نمای ساختگی."""
    return NS(pk=pk, image_prompt=prompt, technique=technique)


def test_the_first_picture_of_a_character_is_made_before_the_others_and_shown_to_them(tmp_path, monkeypatch):
    """آزمون: ترتیبِ ساخت و انتخابِ عکسِ مرجع؛ عکسِ تنهای شخصیت بر عکسِ دونفره مقدم است و مدل همان عکس را می‌گیرد."""
    a, b = f"Main character: {LOOK}. ", f"Second character: {CAT}. "
    shots = [shot(1, a + b + "The man holds the cat."), shot(2, a + "The man waters a pot."), shot(3, "Close-up of soil."), shot(4, f"Main character: {CAT}. The cat sleeps.")]
    waves = same_person.waves(shots, shots, lambda s: None)
    assert [[s.pk for s in w] for w in waves] == [[1, 3], [2, 4]]
    pics = {}
    for pk in (1, 2):
        pics[pk] = tmp_path / f"{pk}.png"
        pics[pk].write_bytes(b"x")
    refs = same_person.references(shot(9, a + b + "The man and the cat dance."), shots, lambda s: pics.get(s.pk))
    assert refs == [(LOOK, pics[2]), (CAT, pics[1])]
    from instai.gpu import compute

    monkeypatch.setattr(compute, "workflow_available", lambda wid: False)
    base = {"prompt": a + b + "The man and the cat dance., soft pastel", "seed": 7, "width": 832, "height": 1472, "steps": 24, "negative_prompt": "x"}
    assert same_person.by_reference(shots[0], refs, base) is None
    monkeypatch.setattr(compute, "workflow_available", lambda wid: wid == same_person.BY_REFERENCE)
    wid, inputs, files, _note = same_person.by_reference(shots[0], refs, base)
    assert wid == "flux2_klein_refs" and files == {"ref.png": pics[2], "ref2.png": pics[1]} and inputs["image2"] == "@input:ref2.png"
    assert inputs["prompt"].count(LOOK) == 1 and "Main character" not in inputs["prompt"] and inputs["prompt"].endswith("The man and the cat dance., soft pastel")
    assert same_person.by_reference(shots[0], [], base) is None


@pytest.mark.parametrize("extra", [{}, {"image2": "@input:ref2.png"}, {"image2": "@input:ref2.png", "image3": "@input:ref3.png"}])
def test_the_graph_only_holds_the_pictures_it_was_given(extra):
    """آزمون: گرهٔ عکسِ بی‌استفاده در گراف نمی‌ماند، زنجیرهٔ مرجع‌ها به راهنما می‌رسد و اندازه مضربِ ۱۶ است."""
    from instai.providers.comfy.workflows import get_workflow

    g = get_workflow("flux2_klein_refs").build({"prompt": "p", "image": "@input:ref.png", "seed": 5, "width": 450, "height": 801, **extra})
    assert sum(1 for n in g.values() if n["class_type"] == "LoadImage") == 1 + len(extra)
    links = [v[0] for n in g.values() for v in n["inputs"].values() if isinstance(v, list)]
    assert all(x in g for x in links) and g["8"]["inputs"]["noise_seed"] == 5
    assert g[g["6"]["inputs"]["positive"][0]]["class_type"] == "ReferenceLatent"
    assert (g["10"]["inputs"]["width"], g["10"]["inputs"]["height"]) == (g["7"]["inputs"]["width"], g["7"]["inputs"]["height"]) == (448, 800)


@pytest.mark.django_db(transaction=True)
def test_the_character_is_remembered_for_the_next_episode(api, worker, monkeypatch, tmp_path):
    """آزمون: شخصیت و ظاهرش در صفحه می‌ماند، اولین عکسش مرجعِ قسمتِ بعد می‌شود و ظاهرِ دستیِ صاحبِ صفحه عوض نمی‌شود."""
    from instai.assets import storage
    from instai.identity.service import ensure_lock
    from instai.pages.models import Character
    from instai.story.models import Episode, Shot
    from tests.test_pipeline_e2e import build_episode

    page, _sid, ep_id = build_episode(api, worker)
    ep = Episode.objects.get(pk=ep_id)
    cast.remember(ep.series.page, [{"name": "آقا مرتضی", "look": LOOK, "shots": [1, 2]}])
    cast.remember(ep.series.page, [{"name": "آقا مرتضی", "look": CAT, "shots": [1, 2]}])
    c = Character.objects.get(page_id=page["id"], name="آقا مرتضی")
    assert ensure_lock(c).anchor == LOOK and ensure_lock(c).status == "draft" and cast.known(ep.series.page) == {"آقا مرتضی": LOOK}
    s = Shot.objects.filter(scene__episode=ep).first()
    s.image_prompt = f"Main character: {LOOK}. The man waves."
    s.save()
    assert same_person.references(s, [], lambda x: None, ep) == []
    pic = tmp_path / "k.png"
    from PIL import Image

    Image.new("RGB", (32, 32)).save(pic)
    asset = storage.register(pic, "episodes/x/k.png", kind="image", role="keyframe", episode=ep, shot=s)
    same_person.keep(ep, s, asset)
    same_person.keep(ep, s, asset)
    assert c.references.count() == 1 and not c.references.get().approved
    assert same_person.references(s, [], lambda x: None, ep) == [(LOOK, storage.storage.path_for(asset.path))]


def body(dx=0.0, arm=0.0):
    """هفده نقطهٔ تنِ یک آدمِ ایستاده در عکسِ ۴۸۰×۸۳۲؛ dx جابه‌جایی، arm بالا آوردنِ دست‌ها."""
    pts = [(207, 117), (216, 101), (189, 116), (247, 107), (180, 142), (318, 206), (159, 216), (330, 300 - arm), (150, 300 - arm), (335, 380 - 2 * arm), (145, 380 - 2 * arm),
           (290, 400), (190, 400), (290, 560), (190, 560), (290, 720), (190, 720)]
    return [[x + dx, y, 0.9] for x, y in pts]


def test_the_head_is_cut_out_of_the_body_points():
    """آزمون: کادرِ سر مربع است، چهره را دارد، از عکس بیرون نمی‌زند و سرِ دیده‌نشده کادر ندارد."""
    from instai.production.pose_match import head_box

    left, top, right, low = head_box(body(), 480, 832)
    assert abs((right - left) - (low - top)) <= 1 and 200 <= right - left <= 270 and left <= 180 and right >= 247 and top == 0 and low >= 216
    assert head_box(body(dx=230), 480, 832)[2] <= 480
    assert head_box([[0, 0, 0.0]] * 17, 480, 832) is None


@pytest.mark.parametrize("after, kept_face", [([body(arm=4)], True), ([body(arm=80)], False), ([body(), body(dx=100)], False), ([], False)])
def test_the_face_of_the_first_shot_is_put_on_the_new_one_only_when_the_body_stays(tmp_path, monkeypatch, after, kept_face):
    """آزمون: چهره عوض می‌شود و اندازهٔ عکس می‌ماند؛ بدنِ عوض‌شده، آدمِ دوم یا آدمِ گم‌شده پذیرفته نمی‌شود."""
    from PIL import Image

    from instai.gpu import compute
    from instai.production import pose_check

    kept, drawn, made = (tmp_path / f"{n}.png" for n in ("kept", "drawn", "made"))
    Image.new("RGB", (480, 832), "red").save(kept)
    Image.new("RGB", (480, 832), "blue").save(drawn)
    Image.new("RGB", (480, 832), "green").save(made)
    asked = []

    def run(ctx, kind, payload, inputs):
        """جانشینِ ComfyUI: عکسِ سبز می‌دهد و ورودی‌ها را نگه می‌دارد."""
        with Image.open(inputs["ref2.png"]) as im:
            asked.append((payload["workflow"], inputs["ref.png"], im.size))
        return NS(of_kind=lambda *a: [made], cleanup=lambda: None)

    monkeypatch.setattr(compute, "run_task", run)
    monkeypatch.setattr(compute, "workflow_available", lambda wid: False)
    assert not same_person.same_face(None, kept, drawn, 1) and not asked
    monkeypatch.setattr(compute, "workflow_available", lambda wid: True)
    monkeypatch.setattr(pose_check, "people", lambda ctx, pics: [[body()], after if pics[0] == drawn else [body()]])
    assert same_person.same_face(None, kept, drawn, 1) is kept_face
    assert asked == [("flux2_klein_refs", drawn, (768, 768))]
    with Image.open(drawn) as im:
        assert im.size == (480, 832) and im.getpixel((5, 5)) == ((0, 128, 0) if kept_face else (0, 0, 255))


def test_the_film_has_a_rhythm():
    """آزمون: حرکتِ دوربین پشتِ سرِ هم تکرار نمی‌شود، نمای خیلی بلندتر از گفتارش کوتاه و نمای کوتاه‌تر بلند می‌شود و نمای بی‌گفتار یا حرکتِ ورزشی نه."""
    from instai.agents import moves
    from instai.agents.storyboard_builder import CALM_MOVES, rhythm

    said = "اوه! این چی شد؟ این گل داره زرد میشه!"
    one = lambda text, sec, prompt="x": {"narration": text, "duration_sec": sec, "image_prompt": prompt, "camera": {"move": "zoom_in", "intensity": 0.5}}      # noqa: E731
    exercise = f"{moves._MAN} {moves.MOVES[7][3]}, {moves._LOOK}."
    sb = {"scenes": [{"shots": [one(said, 7), one("", 6)]}, {"shots": [one(said, 9, exercise), one(said, 4), one(said, 2)]}]}
    assert rhythm(sb) == {"moves": 4 - [s["camera"]["move"] for sc in sb["scenes"] for s in sc["shots"]][1:].count("zoom_in"), "shorter": 1, "longer": 2}
    shots = [s for sc in sb["scenes"] for s in sc["shots"]]
    got = [s["camera"]["move"] for s in shots]
    assert got[0] == "zoom_in" and all(a != b for a, b in zip(got, got[1:])) and set(got) <= set(CALM_MOVES)
    assert [s["duration_sec"] for s in shots] == [5.3, 6, 9, 5.3, 5.3]             # دو نمای کوتاه‌تر از گفتارشان بلند شد (یخ نمی‌زند)
    still = {"scenes": [{"shots": [{**one(said, 3), "camera": {"move": "static"}} for _ in range(3)]}]}
    assert rhythm(still)["moves"] == 0


STANDING = [[100, 40, .9], [106, 34, .9], [94, 34, .9], [112, 38, .9], [88, 38, .9], [130, 80, .9], [70, 80, .9], [140, 130, .9], [60, 130, .9], [142, 175, .9], [58, 175, .9],
            [120, 180, .9], [80, 180, .9], [120, 250, .9], [80, 250, .9], [120, 320, .9], [80, 320, .9]]


def test_the_reference_shows_the_head_and_chest_but_never_the_legs(tmp_path, monkeypatch, settings):
    """آزمون: حالتِ بدنِ نمای قبل به نمای تازه نمی‌رود: مرجعِ یک آدم سر و بالاتنه است؛ عکسِ چند شخصیتی، حیوان و نبودِ نگهبان همان عکسِ کامل می‌ماند."""
    from PIL import Image

    from instai.gpu import compute
    from instai.production import pose_check, pose_match

    settings.MEDIA_ROOT = tmp_path
    box = pose_match.upper_box(STANDING, 200, 360)
    assert box[1] < 34 and 80 < box[3] < 130 and box[0] < 70 and box[2] > 130                     # بالای سر تا سینه، نه تا لگن
    assert pose_match.upper_box([[0, 0, 0]] * 17, 200, 360) is None
    one, two = tmp_path / "one.png", tmp_path / "two.png"
    for p in (one, two):
        Image.new("RGB", (200, 360), "grey").save(p)
    monkeypatch.setattr(compute, "workflow_available", lambda wid: wid == same_person.BY_REFERENCE)
    seen = []
    monkeypatch.setattr(pose_check, "people", lambda ctx, pics: seen.append(pics) or [[STANDING]])
    refs, face = same_person.near(None, [(LOOK, one)])
    assert refs[0][1].name.endswith("-upper.png") and face.name.endswith("-face.png")
    with Image.open(refs[0][1]) as im:
        assert im.height < 130
    same_person.near(None, [(LOOK, one)])
    assert len(seen) == 1                                                                       # هر عکس فقط یک بار سنجیده می‌شود
    wid, inputs, files, _ = same_person.by_reference(shot(1, f"Main character: {LOOK}. He runs."), refs, {"prompt": f"Main character: {LOOK}. He runs.", "width": 480, "height": 832}, face)
    assert files == {"ref.png": refs[0][1], "ref2.png": face} and "image 2 shows the head" in inputs["prompt"] and "body position of this scene" in inputs["prompt"]
    assert "two arms and two hands" in inputs["prompt"]
    assert same_person.near(None, [(CAT, two)], [two]) == ([(CAT, two)], None)                  # مرد و گربه در یک عکس: گربه نباید بریده شود
    monkeypatch.setattr(pose_check, "people", lambda ctx, pics: [[]])
    assert same_person.near(None, [(CAT, two)]) == ([(CAT, two)], None)
    monkeypatch.setattr(pose_check, "people", lambda ctx, pics: None)
    assert same_person.near(None, [(CAT, two)]) == ([(CAT, two)], None)


@pytest.mark.parametrize("prompt, clean", [
    ("The man gestures in front of colorful flowers, a small can in his hand. A sign reads 'گل‌هاتون پژمرده شدن؟'", "The man gestures in front of colorful flowers, a small can in his hand."),
    ("Main character: a man in a green shirt. The man stands in a shop. Persian calligraphy hangs on the wall.", "Main character: a man in a green shirt. The man stands in a shop."),
    ("The man holds a sign that says \"SALE\" in a street.", "The man holds a sign in a street."),
    ("Close-up of the man's hands in the soil on a windowsill.", "Close-up of the man's hands in the soil on a windowsill."),
    ("", "")])
def test_no_written_words_are_asked_of_the_picture_model(prompt, clean):
    """آزمون: تابلو و خط از وصفِ عکس می‌رود، کارِ اصلیِ نما و آپاستروفِ انگلیسی می‌ماند."""
    from instai.agents.storyboard_builder import without_writing

    assert without_writing(prompt) == clean


@pytest.mark.django_db(transaction=True)
def test_characters_of_an_old_draft_do_not_pile_up(api, worker):
    """آزمون: شخصیتی که فقط در پیش‌نویسِ قبلیِ استوری‌بورد بود برداشته می‌شود؛ شخصیتِ دستیِ صاحبِ صفحه، شخصیتِ ویرایش‌شده و آن که در صحنه‌ای هست می‌ماند."""
    from instai.identity.service import ensure_lock
    from instai.pages.models import Character
    from instai.story.models import Episode
    from tests.test_pipeline_e2e import build_episode

    page, _sid, ep_id = build_episode(api, worker)
    ep = Episode.objects.get(pk=ep_id)
    p = ep.series.page
    names = ("پیش‌نویس", "ویرایش‌شده", "در صحنه")
    cast.remember(p, [{"name": n, "look": f"{LOOK} number {i}", "shots": [1]} for i, n in enumerate(names)])
    mine = Character.objects.create(page=p, name="دستی", appearance=LOOK)
    ensure_lock(mine)
    rows = {n: Character.objects.get(page=p, name=n) for n in names}
    Character.objects.filter(pk=rows["ویرایش‌شده"].pk).update(role="مجری")
    rows["در صحنه"].scenes.add(ep.scenes.first())
    assert rows["در صحنه"].pk in cast.drafts_of(ep)
    assert cast.forget({mine.pk, *(r.pk for r in rows.values())}) == 1
    left = set(Character.objects.filter(page=p).values_list("name", flat=True))
    assert "پیش‌نویس" not in left and {"ویرایش‌شده", "در صحنه", "دستی"} <= left


def test_a_film_with_a_character_is_drawn_by_one_model(monkeypatch):
    """آزمون: در فیلمِ شخصیت‌دار عکسِ اول هم با همان مدلِ بقیه کشیده می‌شود (بی عکسِ مرجع، چهار گام)؛ فیلمِ بی‌شخصیت، مدلِ آماده‌نشده و مدلِ برگزیدهٔ صاحبِ برنامه دست نمی‌خورد."""
    from instai.core import settings_store as store
    from instai.gpu import compute
    from instai.providers.comfy.workflows import get_workflow

    ready, chosen = {"on": True}, {"id": store.DEFAULTS["image_workflow"][1]}
    monkeypatch.setattr(compute, "workflow_available", lambda wid: ready["on"])
    monkeypatch.setattr(store, "effective", lambda key, *a, **k: chosen["id"])
    one = NS(pk=1, image_prompt=f"Main character: {LOOK}. The man waves in a garden.", technique="puppet_2d")
    plain = NS(pk=2, image_prompt="A lamp on a table.", technique="still_kenburns")
    assert same_person.one_hand([plain, one]) and not same_person.one_hand([plain])
    chosen["id"] = "another_model"
    assert not same_person.one_hand([one])
    chosen["id"], ready["on"] = store.DEFAULTS["image_workflow"][1], False
    assert not same_person.one_hand([one])
    wid, inputs, files, _note = same_person.from_text(one, {"prompt": one.image_prompt + ", soft pastel", "negative_prompt": "x", "seed": 3, "steps": 20, "width": 832, "height": 1472})
    assert wid == same_person.BY_REFERENCE and not files and "Main character" not in inputs["prompt"] and "pink shirt" in inputs["prompt"] and "steps" not in inputs
    g = get_workflow(wid).build(inputs)
    assert not [n for n in g.values() if n["class_type"] in ("LoadImage", "ReferenceLatent")] and g["7"]["inputs"]["steps"] == 4
    assert g["6"]["inputs"]["positive"] == ["4", 0] and g["6"]["inputs"]["negative"] == ["5", 0]


def test_a_vague_look_is_cleaned():
    """آزمون: «indeterminate age» از جملهٔ ظاهر می‌رود و بقیه می‌ماند."""
    assert cast.clean_look("a cartoon man, indeterminate age, a round face, short black hair, a blue waistcoat, dark trousers") == "a cartoon man, a round face, short black hair, a blue waistcoat, dark trousers"
    assert cast.clean_look("a woman of unknown age, a blue scarf, a long green tunic and white shoes").startswith("a woman, a blue scarf")


def test_a_person_is_a_man_or_a_woman():
    """«a cartoon person» به یک مرد یا زن قطعی می‌شود و ضمیرهای وصف با او یکی."""
    from instai.agents import cast

    assert cast.settle("a cartoon person, with a round face, clean-shaven, in grey pajamas", ["her mouth slightly open"]).startswith("a cartoon man,")
    assert cast.settle("a cartoon person, with a round face, in grey pajamas", ["She smiles.", "her mouth"]).startswith("a cartoon woman,")
    assert cast.settle("a grey cat with white paws and a red collar", ["She sleeps."]) == "a grey cat with white paws and a red collar"
    assert cast.one_gender("She is lying in bed, her mouth open. A lamp stands beside her.", "a cartoon man, about 30") == "He is lying in bed, his mouth open. A lamp stands beside him."
    assert cast.one_gender("He holds his cup.", "a woman in a green coat") == "She holds her cup."
    assert cast.one_gender("She smiles.", "a grey cat") == "She smiles."


def test_the_removed_look_leaves_a_clean_sentence():
    """بعد از برداشتنِ مو «doctor and mint-green glasses» نمی‌ماند."""
    from instai.agents import cast

    assert cast.without_own_look("A friendly, animated doctor with white hair and mint-green glasses sits at a desk.") == "A friendly, animated doctor with mint-green glasses sits at a desk."


def test_a_woman_never_gets_the_look_of_a_man():
    """ظاهرِ ثبت‌شدهٔ مرد روی «a young woman» نمی‌نشیند، حتی اگر مدل همان نام را گفته باشد."""
    from instai.agents import cast

    look = "a cartoon person, with a round face, short dark hair, clean-shaven, wearing grey pajamas"
    board = {"scenes": [{"shots": [{"image_prompt": "A young woman sleeps on a sofa.", "technique": "still_kenburns"}, {"image_prompt": "A man sits on his bed.", "technique": "still_kenburns"},
                                   {"image_prompt": "The person yawns in the bedroom.", "technique": "still_kenburns"}]}]}
    cast.apply(board, [{"name": "sleeper", "called": [], "short": "the person", "look": look, "shots": [1, 2, 3]}], {"sleeper": cast.settle(look, [])})
    texts = [s["image_prompt"] for s in board["scenes"][0]["shots"]]
    assert texts[0] == "A young woman sleeps on a sofa." and all(t.startswith("Main character: a cartoon man,") for t in texts[1:])


def test_the_same_woman_is_one_woman():
    """«the same woman» و «the woman from the beginning» یک نفر می‌شوند، حتی اگر مدل او را در فهرست نیاورد؛ مردِ پارک جداست."""
    from instai.agents import cast

    def board():
        """چهار نما: زن، همان زن، یک مرد، همان زن از نو."""
        return {"scenes": [{"shots": [{"technique": "puppet_2d", "image_prompt": t} for t in (
            "A friendly, young woman with short, wavy brown hair sits at a wooden desk. She holds a mug.", "Waist-up shot of the same woman, looking at the camera.",
            "A young man with glasses sits on a park bench.", "The friendly, young woman from the beginning sits at her desk.")]}]}

    b = board()
    assert cast.linked(b) == [{"noun": "woman", "shots": [1, 2, 4]}]
    wrong = [{"name": "sleeper", "called": [], "short": "the man", "look": "a cartoon man, about 30 years old, with short dark hair", "shots": [2, 3]}]
    people = cast.add_linked(b, wrong, cast.linked(b), True)
    assert [p["shots"] for p in people] == [[3], [1, 2, 4]] and people[1]["look"].startswith("a cartoon woman, about 28 years old, with short, wavy brown hair, wearing")
    cast.apply(b, people)
    texts = [s["image_prompt"] for s in b["scenes"][0]["shots"]]
    assert all(t.startswith("Main character: a cartoon woman,") for t in (texts[0], texts[1], texts[3])) and "woman" not in texts[2]
    found = [{"name": "Host", "called": [], "short": "the woman", "look": "a cartoon woman, with short brown hair, in a red dress", "shots": [1]}]
    assert cast.add_linked(board(), found, cast.linked(board()), True)[0]["shots"] == [1, 2, 4]


@pytest.mark.django_db(transaction=True)
def test_everybody_of_the_story_gets_a_calm_reference_face_before_the_first_shot(api, worker, monkeypatch, tmp_path):
    """آزمون: چهرهٔ مرجع یک بار کشیده می‌شود (بی حیوان و بی نمای سه‌بعدی)، در ساختِ دوباره همان می‌ماند، مرجعِ همهٔ نماهاست و همهٔ نماها با هم ساخته می‌شوند."""
    from PIL import Image

    from instai.gpu import compute
    from instai.identity.service import ensure_lock
    from instai.pages.models import Character
    from instai.production import pose_check
    from instai.story.models import Episode
    from instai.styles import modest_check
    from tests.test_pipeline_e2e import build_episode

    page, _sid, ep_id = build_episode(api, worker)
    ep = Episode.objects.get(pk=ep_id)
    cast.remember(ep.series.page, [{"name": "آقا مرتضی", "look": LOOK, "shots": [1, 2]}])
    c = Character.objects.get(page_id=page["id"], name="آقا مرتضی")
    a, b = f"Main character: {LOOK}. ", f"Second character: {CAT}. "
    shots = [shot(1, a + "The man looks worried."), shot(2, a + b + "The man holds the cat."), shot(3, a + "He talks.", "three_d")]
    asked, hands = [], iter([1, 0, 0, 0, 0])
    monkeypatch.setattr(compute, "workflow_available", lambda wid: wid == same_person.BY_REFERENCE)
    monkeypatch.setattr(same_person, "_paint", lambda ctx, inputs, files, target, size=None: asked.append((inputs, files)) or Image.new("RGB", (32, 64), "grey").save(target) or True)
    monkeypatch.setattr(pose_check, "extra_hands", lambda ctx, p: next(hands))
    monkeypatch.setattr(pose_check, "people", lambda ctx, pics: None)
    monkeypatch.setattr(modest_check, "check", lambda p, prompt: [])
    ctx = NS(check=lambda: None, progress=lambda *a: None, job=NS(pk=0))
    faces = same_person.portraits(ctx, ep, shots, shots, lambda s: None, "soft pastel")
    assert set(faces) == {LOOK} and faces[LOOK].is_file() and len(asked) == 2                      # سه دست داشت ⇐ یک بار دیگر
    text = asked[0][0]["prompt"]
    assert "calm friendly face" in text and "soft pastel" in text and "Main character" not in text and not asked[0][1] and asked[0][0]["seed"] != asked[1][0]["seed"]
    assert [r.label for r in c.references.all()] == [same_person.PORTRAIT] and not c.references.get().approved
    assert same_person.portraits(ctx, ep, shots, shots, lambda s: None, "soft pastel") == faces and len(asked) == 2
    assert same_person.references(shots[1], shots, lambda s: None, ep, faces) == [(LOOK, faces[LOOK])]
    assert [[s.pk for s in w] for w in same_person.waves(shots[:2], shots, lambda s: None, faces)] == [[1, 2]]
    assert same_person.near(ctx, [(LOOK, faces[LOOK])], faces.values()) == ([(LOOK, faces[LOOK])], None)
    wid, inputs, files, _note = same_person.by_reference(shots[0], [(LOOK, faces[LOOK])], {"prompt": shots[0].image_prompt, "width": 480, "height": 832})
    assert files == {"ref.png": faces[LOOK]} and "image 2" not in inputs["prompt"] and "are not copied from them" in inputs["prompt"]
    # سبکِ دیگر ⇐ چهرهٔ دیگر، از روی همان آدم؛ فیلمِ نیمه‌ساخته ⇐ آدمش عوض نمی‌شود
    other = same_person.portraits(ctx, ep, shots, shots, lambda s: None, "clay film")
    assert other[LOOK] != faces[LOOK] and asked[-1][1] == {"ref.png": faces[LOOK]} and c.references.count() == 1
    assert same_person.portraits(ctx, ep, shots[1:2], shots, lambda s: faces[LOOK] if s.pk == 1 else None, "ink") == {}
    assert ensure_lock(c).anchor == LOOK
    # عکسی که مدل نداد یا پوششش درست نبود ⇐ راهِ همیشگی
    monkeypatch.setattr(modest_check, "check", lambda p, prompt: ["bare"])
    monkeypatch.setattr(pose_check, "extra_hands", lambda ctx, p: 0)
    assert same_person.portraits(ctx, ep, shots, shots, lambda s: None, "oil") == {}
