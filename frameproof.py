"""Frameproof: trim vertical MP4 clips, mark a region and check protected pixels."""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from dataclasses import dataclass
from fractions import Fraction
from tempfile import TemporaryDirectory

VERSION = "0.1.0"
MAX_FRAMES = 10_800
MAX_SECONDS = 180
THRESHOLD = 0.965
Box = tuple[int, int, int, int]


class Error(Exception):
    """A short, safe message which never interpolates user input."""


def require(condition, message):
    if not condition:
        raise Error(message)


def local_path(value: str, *, new=False, directory=False) -> Path:
    """Reject links, device paths and network names before calling FFmpeg."""
    path = Path(value)
    require(value and not value.startswith(("//", "\\")) and ".." not in path.parts
            and "://" not in value, "Use a local path without parent references.")
    if os.name == "nt":
        import ctypes
        require(not path.drive or (path.is_absolute() and len(path.drive) == 2),
                "Use a local drive.")
        require(not path.root or path.drive, "Supply a drive letter for an absolute path.")
        require(ctypes.windll.kernel32.GetDriveTypeW(path.absolute().anchor) in (2, 3, 6),
                "Choose a local disk.")
    path = path.absolute()
    require(directory or path.suffix.lower() == ".mp4", "Use an MP4 file.")
    reserved = getattr(os.path, "isreserved", lambda s: Path(s).is_reserved())
    for part in path.parts[1:]:
        require(":" not in part and not part.endswith((".", " "))
                and (os.name != "nt" or not reserved(part)), "Unsupported path component.")
    for item in [*reversed(path.parents), path]:
        try:
            info = item.lstat()
        except FileNotFoundError:
            require(new and item == path, "Input or parent directory is missing.")
            return path
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "Links and reparse points are unsupported.")
        if item != path:
            require(stat.S_ISDIR(info.st_mode), "A parent is not a directory.")
    require(not new, "Destination already exists. Choose a new name.")
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and 12 <= info.st_size <= 512 * 1024**2,
            "Choose a regular MP4 file of at most 512 MiB without hard links.")
    with path.open("rb") as handle:
        require(handle.read(8)[4:] == b"ftyp", "Expected an MP4 file header.")
    return path


def executable(name: str) -> Path:
    """Avoid implicit Windows working-directory and PATHEXT lookups."""
    filename = name + (".exe" if os.name == "nt" else "")
    for entry in os.get_exec_path():
        folder = Path(entry)
        if not folder.is_absolute() or str(folder).startswith(("//", "\\")):
            continue
        if os.name == "nt":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) not in (2, 3, 6):
                continue
        if folder.resolve() == Path.cwd().resolve():
            continue
        binary = folder / filename
        if binary.is_file() and os.access(binary, os.X_OK):
            resolved = binary.resolve()
            if resolved.parent != Path.cwd().resolve():
                return resolved
    raise Error(f"Add a trusted {name} executable to an absolute PATH directory.")


def run(tool: str, args: list[str], *, data: bytes | None = None) -> bytes:
    binary = executable(tool)
    options = ["-v", "error", "-max_alloc", "134217728"]
    if tool == "ffmpeg":
        options += ["-nostdin", "-n", "-xerror", "-filter_threads", "2",
                    "-filter_complex_threads", "2"]
    env = {"LC_ALL": "C"}
    if "SystemRoot" in os.environ:
        env["SystemRoot"] = os.environ["SystemRoot"]
    try:
        proc = subprocess.run(
            [str(binary), *options, *args], cwd=binary.parent, env=env,
            input=data, stdin=subprocess.DEVNULL if data is None else None,
            capture_output=True, timeout=240, check=False,
        )
    except subprocess.TimeoutExpired:
        raise Error(f"{tool} timed out. Try a shorter clip.") from None
    require(proc.returncode == 0 and not proc.stderr,
            f"{tool} reported an error. Check the media and installed codecs.")
    return proc.stdout


def media_input(path: Path) -> list[str]:
    return ["-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0",
            "-use_absolute_path", "0", "-threads", "2", "-i", str(path)]


@dataclass(frozen=True)
class Clip:
    width: int
    height: int
    frames: int
    fps: Fraction
    sample_rate: int
    channels: int


def inspect(path: Path) -> Clip:
    fields = ("stream=codec_type,codec_name,width,height,pix_fmt,color_range,color_transfer,"
              "sample_aspect_ratio,avg_frame_rate,time_base,nb_frames,start_pts,duration,"
              "sample_rate,channels:stream_disposition=attached_pic:stream_side_data=rotation")
    streams = json.loads(run("ffprobe", [
        "-show_entries", fields, "-of", "json", *media_input(path),
    ]))["streams"]
    video = [s for s in streams if s["codec_type"] == "video"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    require(len(video) == 1 and len(audio) <= 1 and len(streams) == 1 + len(audio),
            "Use one video stream and at most one audio stream.")
    v = video[0]
    w, h, n = v["width"], v["height"], int(v["nb_frames"])
    fps = Fraction(v["avg_frame_rate"])
    require(16 <= w < h <= 1920 and w <= 1080 and w % 2 == h % 2 == 0,
            "Use an even portrait frame up to 1080 x 1920.")
    require(1 <= fps <= 60 and 1 <= n <= MAX_FRAMES and n / fps <= MAX_SECONDS,
            "Use a clip up to 180 seconds at 1 to 60 fps.")
    require(v["codec_name"] == "h264" and v["pix_fmt"] == "yuv420p"
            and v.get("color_range", "tv") == "tv"
            and v.get("color_transfer") not in ("smpte2084", "arib-std-b67")
            and v.get("sample_aspect_ratio", "1:1") == "1:1"
            and not v["disposition"]["attached_pic"]
            and not any("rotation" in side for side in v.get("side_data_list", [])),
            "Use square-pixel SDR H.264 yuv420p without display transforms.")
    require(v["start_pts"] == 0 and abs(float(v["duration"]) - n / fps) < 0.001,
            "Video timing is inconsistent or does not start at zero.")
    hz = channels = 0
    if audio:
        a = audio[0]
        hz, channels = int(a["sample_rate"]), a["channels"]
        require(a["codec_name"] == "aac" and hz in (44100, 48000)
                and channels in (1, 2) and a["start_pts"] == 0
                and abs(float(a["duration"]) - n / fps) <= 0.05,
                "Use aligned mono or stereo AAC at 44.1 or 48 kHz.")
        samples = 0
        audio_frames = json.loads(run("ffprobe", [
            "-select_streams", "a:0", "-read_intervals", "%+#18000",
            "-show_entries", "frame=pts,nb_samples:frame_side_data=",
            "-of", "json", *media_input(path),
        ]))["frames"]
        for frame in audio_frames:
            require(frame["pts"] * Fraction(a["time_base"]) * hz == samples,
                    "Audio has a timestamp gap.")
            samples += frame["nb_samples"]
        require(samples and abs(samples / hz - n / fps) <= 0.05,
                "Decoded audio duration differs from the video by over 50 ms.")
    # Check actual frame timestamps. Matching average rates alone can hide VFR.
    decoded = json.loads(run("ffprobe", [
        "-select_streams", "v:0", "-read_intervals", f"%+#{n + 1}",
        "-show_entries", "frame=pts,width,height,pix_fmt,interlaced_frame:frame_side_data=",
        "-of", "json", *media_input(path),
    ]))["frames"]
    step = 1 / (fps * Fraction(v["time_base"]))
    require(len(decoded) == n and all(
        frame["pts"] == i * step and frame["width"] == w and frame["height"] == h
        and frame["pix_fmt"] == "yuv420p" and not frame["interlaced_frame"]
        for i, frame in enumerate(decoded)
    ), "Use progressive, constant-rate video with consistent timestamps and dimensions.")
    return Clip(w, h, n, fps, hz, channels)


def rectangle(value: str, clip: Clip) -> Box:
    require(re.fullmatch(r"[0-9]{1,4}(,[0-9]{1,4}){3}", value), "Expected X,Y,W,H.")
    x, y, w, h = map(int, value.split(","))
    require(all(n % 2 == 0 for n in (x, y, w, h)) and min(w, h) >= 16
            and x + w <= clip.width and y + h <= clip.height,
            "Use even coordinates and dimensions, at least 16 x 16, entirely in frame.")
    return x, y, w, h


def window(clip: Clip, start: int, count: int | None) -> int:
    count = clip.frames - start if count is None else count
    require(start >= 0 and count > 0 and start + count <= clip.frames,
            "Select a nonempty range within the source.")
    return count


def output_args(path: Path) -> list[str]:
    return ["-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
            "-c:v", "libx264", "-threads", "2", "-crf", "16", "-preset", "fast",
            "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", "-movflags", "+faststart",
            "-f", "mp4", str(path)]


def render(source: Path, target: Path, clip: Clip, start: int, count: int,
           mark: str | None, color: str | None, stroke: int) -> None:
    graph = f"trim=start_frame={start}:end_frame={start + count},setpts=PTS-STARTPTS"
    if mark is not None:
        x, y, w, h = rectangle(mark, clip)
        color = "FFFFFF" if color is None else color
        require(re.fullmatch(r"[a-fA-F0-9]{6}", color), "Use six hexadecimal color digits.")
        require(0 <= stroke < min(w, h) / 2 and stroke % 2 == 0,
                "Choose an even stroke smaller than half the short edge. Zero fills the box.")
        graph += f",drawbox={x}:{y}:{w}:{h}:color=0x{color}:t={stroke or 'fill'}"
    else:
        require(color is None and not stroke, "Use --mark with --color or --stroke.")
    args = [*media_input(source), "-map", "0:v:0", "-vf", graph]
    if clip.sample_rate:
        first = round(start * clip.sample_rate / clip.fps)
        last = round((start + count) * clip.sample_rate / clip.fps)
        args += ["-map", "0:a:0", "-af",
                 f"atrim=start_sample={first}:end_sample={last},asetpts=PTS-STARTPTS",
                 "-c:a", "aac", "-b:a", "160k"]
    run("ffmpeg", [*args, *output_args(target)])
    require(inspect(target) == Clip(clip.width, clip.height, count, clip.fps,
                                    clip.sample_rate, clip.channels),
            "Rendered stream properties differ from the requested edit.")


def compare(source: Path, target: Path, start: int, count: int, box: Box,
            threshold: float) -> dict:
    x, y, w, h = box
    crop = f"crop={w}:{h}:{x}:{y},settb=1/1,setpts=N"
    graph = (f"[0:v]trim=start_frame={start}:end_frame={start + count},{crop}[ref];"
             f"[1:v]{crop}[edit];[ref][edit]ssim=stats_file=-:shortest=1:repeatlast=0[v]")
    raw = run("ffmpeg", [*media_input(source), *media_input(target),
                         "-filter_complex", graph, "-map", "[v]", "-an", "-f", "null", "-"])
    pairs = re.findall(rb"^n:([0-9]+) .*?All:([-0-9.]+)", raw, re.MULTILINE)
    require(len(pairs) == count and all(int(n) == i + 1 for i, (n, _) in enumerate(pairs)),
            "Incomplete comparison. No verdict issued.")
    scores = [float(value) for _, value in pairs]
    worst = min(range(count), key=scores.__getitem__)
    return {"region": box, "minimum_ssim": scores[worst], "worst_frame": worst,
            "source_frame": start + worst, "below_threshold": sum(s < threshold for s in scores)}


def check(source: Path, target: Path, start: int, count: int | None,
          regions: list[str], threshold: float) -> dict:
    require(1 <= len(regions) <= 4, "Select one to four protected regions.")
    require(math.isfinite(threshold) and 0 < threshold <= 1, "Use a threshold in (0, 1].")
    clip = inspect(source)
    count = window(clip, start, count)
    boxes = [rectangle(value, clip) for value in regions]
    expected = Clip(clip.width, clip.height, count, clip.fps, clip.sample_rate, clip.channels)
    if inspect(target) != expected:
        return {"status": "fail", "reason": "duration, dimensions, fps or audio layout differs"}
    results = [compare(source, target, start, count, box, threshold) for box in boxes]
    passed = all(item["below_threshold"] == 0 for item in results)
    return {"status": "pass" if passed else "fail", "frames": count,
            "start": start, "threshold": threshold, "regions": results}


def commit_new_file(staged: Path, destination: Path) -> None:
    # Windows rename fails on collision, POSIX rename would replace a file.
    if os.name == "nt":
        os.rename(staged, destination)
    else:
        staged.chmod(0o600)
        os.link(staged, destination)


def demo(dest: Path) -> dict:
    artwork = Path(__file__).resolve().with_name("demo_art.py")
    info = artwork.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "Restore the bundled demo_art.py file.")
    spec = importlib.util.spec_from_file_location("demo_art", artwork)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    with TemporaryDirectory(dir=dest.parent) as tmp:
        source, good, bad = [Path(tmp) / n for n in ("source.mp4", "clear.mp4", "covered.mp4")]
        run("ffmpeg", ["-f", "image2pipe", "-framerate", "24", "-c:v", "png", "-threads", "2",
                       "-i", "pipe:0", "-f", "lavfi", "-i",
                       "sine=frequency=440:sample_rate=48000:duration=3",
                       "-vf", module.typography(),
                       "-af", "volume=0.25,afade=t=in:d=0.1,afade=t=out:st=2.9:d=0.1",
                       "-c:a", "aac", *output_args(source)], data=module.frames())
        clip = inspect(source)
        region = "64,1000,592,168"
        render(source, good, clip, 12, 48, "64,296,592,592", "FFFFFF", 6)
        render(source, bad, clip, 12, 48, region, "FFFFFF", 0)
        positive = check(source, good, 12, 48, [region], THRESHOLD)
        negative = check(source, bad, 12, 48, [region], THRESHOLD)
        require(positive["status"] == "pass" and negative["status"] == "fail"
                and "regions" in negative, "Demo did not produce the expected results.")
        dest.mkdir(mode=0o700)
        for file in (source, good, bad):
            commit_new_file(file, dest / file.name)
    return {"status": "ok", "clear": positive, "covered": negative}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Error("Invalid arguments. See --help for usage.")


def main() -> int:
    parser = Parser(prog="frameproof", description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"Frameproof {VERSION}")
    subs = parser.add_subparsers(dest="command", required=True)
    sample = subs.add_parser("demo", help="build and verify three synthetic clips")
    sample.add_argument("directory", help="new local directory")
    edit = subs.add_parser("edit", help="trim and optionally mark an area", allow_abbrev=False)
    test = subs.add_parser("check", help="compare protected areas", allow_abbrev=False)
    for sub in (edit, test):
        sub.add_argument("source", help="original portrait MP4")
        sub.add_argument("target", help="new output MP4" if sub is edit else "edited MP4")
        sub.add_argument("--start", type=int, default=0, help="zero-based source frame (default 0)")
        sub.add_argument("--frames", type=int, help="frames to retain (default through end)")
    edit.add_argument("--mark", metavar="X,Y,W,H", help="solid rectangle, in pixels")
    edit.add_argument("--color", help="six hex digits (default FFFFFF)")
    edit.add_argument("--stroke", type=int, default=0, help="even outline width, 0 for solid")
    test.add_argument("--protect", metavar="X,Y,W,H", action="append", required=True,
                      help="area to compare in pixels, repeat up to four times")
    test.add_argument("--threshold", type=float, default=THRESHOLD, help="minimum SSIM (0.965)")
    args = parser.parse_args()
    if args.command == "demo":
        result = demo(local_path(args.directory, new=True, directory=True))
    else:
        source = local_path(args.source)
        target = local_path(args.target, new=args.command == "edit")
        if args.command == "check":
            result = check(source, target, args.start, args.frames, args.protect, args.threshold)
        else:
            clip = inspect(source)
            count = window(clip, args.start, args.frames)
            with TemporaryDirectory(dir=target.parent) as tmp:
                staged = Path(tmp) / "edit.mp4"
                render(source, staged, clip, args.start, count, args.mark, args.color, args.stroke)
                commit_new_file(staged, target)
            result = {"status": "ok", "frames": count, "start": args.start,
                      "fps": str(clip.fps), "audio_channels": clip.channels}
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(result["status"] == "fail")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Error as exc:
        print(f"Frameproof: {exc}", file=sys.stderr)
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError):
        print("Frameproof: unsupported or inconsistent stream data.", file=sys.stderr)
    except OSError:
        print("Frameproof: check local file permissions, space and hard-link support.", file=sys.stderr)
    except KeyboardInterrupt:
        print("Frameproof: interrupted.", file=sys.stderr)
    sys.exit(2)
