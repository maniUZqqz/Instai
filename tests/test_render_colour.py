"""رنگِ فیلم از اول تا آخر: هر چه وارد شود (عکس، کلیپِ بی‌برچسب، BT.709، بردِ کامل) در فیلمِ آخر همان رنگ دیده می‌شود."""
import subprocess

import numpy as np
import pytest
from PIL import Image

from instai.render import assemble, colour, delivery, ffmpeg, retake

W, H = 360, 640
PATCHES = [(200, 30, 30), (30, 160, 50), (240, 200, 20), (30, 60, 190), (222, 170, 140), (128, 128, 128)]


def _picture(path):
    """یک عکسِ یک‌رنگ."""
    im = Image.new("RGB", (W, H))
    for i, c in enumerate(PATCHES):
        im.paste(c, (0, i * H // 6, W, (i + 1) * H // 6))
    im.save(path)
    return path


def _clip(png, out, matrix, rng, tag):
    """یک کلیپِ دوثانیه‌ای از همان رنگ‌ها با ماتریس، برد و برچسبِ خواسته‌شده."""
    labels = ["-color_range", rng, "-colorspace", tag, "-color_primaries", tag, "-color_trc", tag] if tag else []
    ffmpeg.run(["-loop", "1", "-t", "2", "-r", "24", "-i", str(png), "-vf", f"scale=out_color_matrix={matrix}:out_range={rng},format=yuv420p,setparams=range={rng}"
                + (f":colorspace={tag}" if tag else ":colorspace=unknown"), "-c:v", "libx264", "-crf", "8", *labels, str(out)])
    return out


def _seen(path, at):
    """شش رنگی که یک پخش‌کننده نشان می‌دهد (فیلمِ آخر باید BT.709 باشد و همین را بگوید)."""
    raw = subprocess.run([ffmpeg.binaries()[0], "-v", "error", "-ss", f"{at}", "-i", str(path), "-frames:v", "1", "-vf",
                          "setparams=range=tv:colorspace=bt709,scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(H, W, 3).astype(float)
    return [a[int((i + .5) * H / 6) - 8:int((i + .5) * H / 6) + 8, W // 2 - 20:W // 2 + 20].mean((0, 1)) for i in range(6)]


def _error(path, at):
    """بیشترین فاصلهٔ رنگ از رنگِ خواسته‌شده."""
    return max(float(np.abs(g - np.array(c)).max()) for g, c in zip(_seen(path, at), PATCHES))


def _film(tmp_path, monkeypatch, lean=False):
    """یک فیلمِ یک‌رنگ با نشانِ خواسته‌شده."""
    monkeypatch.setattr(assemble, "small_machine", lambda: lean)
    png = _picture(tmp_path / "a.png")
    made = [_clip(png, tmp_path / "none.mp4", "bt601", "tv", ""), _clip(png, tmp_path / "hd.mp4", "bt709", "tv", "bt709"), _clip(png, tmp_path / "comfy.mp4", "bt601", "pc", "bt470bg")]
    shots = [assemble.ShotSpec(key="p", duration=1.5, image=str(png), camera={"move": "static"})]
    shots += [assemble.ShotSpec(key=f"v{i}", duration=1.5, video=str(p)) for i, p in enumerate(made)]
    opts = assemble.RenderOptions(width=W, height=H, fps=24, subtitles=False)
    work = tmp_path / ("lean" if lean else "full")
    work.mkdir()
    clips = [assemble.render_shot_clip(s, opts, work / f"{s.key}.mp4", duration=1.5) for s in shots]
    made = assemble.assemble(shots, clips, opts, work / "film.mp4", work)
    return made["path"], made["timeline"]


@pytest.mark.parametrize("lean", [False, True])
def test_every_source_shows_its_own_colours_in_the_finished_film(tmp_path, monkeypatch, lean):
    """آزمون: عکس، کلیپ و نمودار هر کدام در فیلمِ نهایی رنگِ خودشان را دارند."""
    film, timeline = _film(tmp_path, monkeypatch, lean)
    assert colour.space(film) == "bt709"                                     # the file says how it must be shown
    errors = [_error(film, t["start"] + t["duration"] / 2) for t in timeline]
    assert max(errors) <= 7, errors


def test_a_network_copy_and_a_retaken_piece_keep_the_colours(tmp_path, monkeypatch):
    """آزمون: نسخهٔ شبکه و تکهٔ دوباره‌ساخته همان رنگ را دارند."""
    film, _t = _film(tmp_path, monkeypatch)
    info = ffmpeg.probe(film)
    out = tmp_path / "net.mp4"
    ffmpeg.run(["-i", film, "-vf", "scale=360:640," + delivery.video_filter("ig_reel", info, "native").split(",", 1)[1], *delivery.video_args("ig_reel"), "-an", str(out)])
    assert colour.space(out) == "bt709" and _error(out, 0.7) <= 7
    assert colour.same_as(film)[0] == colour.TO_709
    assert colour.same_as(tmp_path / "comfy.mp4")[0] == colour.HOUSE and colour.same_as(tmp_path / "missing.mp4")[0] == colour.HOUSE


def test_retake_joins_the_new_piece_in_the_films_own_colour(tmp_path, monkeypatch):
    """آزمون: تکهٔ تازه با رنگِ همان فیلم وصل می‌شود."""
    film, _t = _film(tmp_path, monkeypatch)
    info = ffmpeg.probe(film)
    n = int(info["duration"] * 24)
    plan = retake.Plan(fps=24, width=W, height=H, total_frames=n, start=24, end=60, before=23, after=60)
    piece = retake.fit_piece(tmp_path / "comfy.mp4", plan, film, tmp_path / "piece.mp4")
    out = retake.stitch(film, piece, plan, tmp_path / "new.mp4")
    assert colour.space(out) == "bt709" and max(_error(out, t) for t in (0.4, 1.7, 3.2)) <= 7


def _striped(shift=0, tint=0):
    """دیواری روشن با خط‌های تیره؛ `shift` جابه‌جایی به راست و `tint` رنگ‌مایهٔ اضافه است."""
    a = np.full((H, W, 3), 190, np.uint8)
    a[:, [x for x in range(W) if (x - shift) % 60 < 8]] = 40
    a[..., 0] = np.clip(a[..., 0].astype(int) + tint, 0, 255)
    return Image.fromarray(a)


def _moving(path, frames):
    """فریم‌ها را بی‌اتلاف در یک کلیپ می‌نویسد."""
    folder = path.with_suffix("")
    folder.mkdir()
    for i, im in enumerate(frames):
        im.save(folder / f"f{i:03d}.png")
    ffmpeg.run(["-framerate", "24", "-i", str(folder / "f%03d.png"), "-c:v", "libx264", "-crf", "4", "-pix_fmt", "yuv420p", str(path)])
    return path


def test_a_seam_is_dissolved_only_when_nothing_moved(tmp_path):
    """محو کردنِ دو فریمِ جابه‌جاشده خطِ دوتایی می‌سازد؛ آن‌جا تکهٔ تازه بی‌محو می‌آید."""
    assert retake.same_place(_striped(), _striped(tint=8)) and not retake.same_place(_striped(), _striped(5))
    film = _moving(tmp_path / "film.mp4", [_striped()] * 40)
    plan = retake.Plan(fps=24, width=W, height=H, total_frames=40, start=10, end=22, before=9, after=22)

    def dark_columns(name, shift):
        """چند ستون تیره در اولین فریمِ تکه هست (شبح ستون‌های خاکستریِ اضافه می‌سازد)."""
        piece = retake.fit_piece(_moving(tmp_path / f"{name}.mp4", [_striped(shift)] * 14), plan, film, tmp_path / f"{name}-fit.mp4", edge=1)
        frame = np.asarray(retake.extract_frames(piece, 0, 1, tmp_path / f"{name}-first")[0] and Image.open(tmp_path / f"{name}-first" / "f001.png").convert("L"))
        return int((frame[H // 2] < 170).sum())

    assert abs(dark_columns("same", 0) - 48) <= 12 and abs(dark_columns("moved", 20) - 48) <= 12


def test_a_rebuilt_part_starts_and_ends_in_the_colour_of_its_neighbours(tmp_path):
    """رنگِ تکه در هر سر همان رنگِ فریمِ سالمِ کنارش است، نه میانگینِ دو سر."""
    from instai.render import colormatch

    first, last = _striped(tint=0), _striped(tint=40)
    first.save(tmp_path / "b.png")
    last.save(tmp_path / "a.png")
    src = _moving(tmp_path / "gen.mp4", [_striped(tint=20)] * 9)
    said = colormatch.match_between(src, tmp_path / "b.png", tmp_path / "a.png", tmp_path / "out.mp4")
    made = list(colormatch.read_frames(tmp_path / "out.mp4", W, H))
    red = [float(np.asarray(im)[..., 0].mean()) for im in (made[0], made[-1], first, last)]
    assert len(made) == said["frames"] == 9 and abs(red[0] - red[2]) < 4 and abs(red[1] - red[3]) < 4 and said["after"] < said["before"]
