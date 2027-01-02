# Frameproof

[По-русски](README.ru.md) · Version 0.1.0 · [MIT license](LICENSE)

**Use Frameproof in Codex** · [Install the desktop plugin](https://github.com/justkamalov/codex-plugins#frameproof) from the [Callweft & Frameproof catalog](https://github.com/justkamalov/codex-plugins).

**Did an overlay cover your captions? Which frame should you check?**
Give Frameproof the original video and the edit. Pick a rectangle around the caption. Frameproof compares that area on every frame and points you to the biggest change.

Frameproof runs in a terminal on your computer. It works with short portrait MP4 files and keeps the footage local. You can also trim a clip and draw an outline or a solid rectangle.

![The edit on the left keeps the caption visible. The white box on the right hides it.](overview.png)

**When to use it.** You are adding graphics to a series of videos. The captions are already visible in the original and you want them to stay intact. You choose the area to compare. Frameproof measures image changes. It cannot read the text, check spelling or locate faces automatically.

## 1. Get ready

You can try this without your own footage. The demo creates a short eclipse video.

1. Extract the entire ZIP into a writable local folder. Find `frameproof.py` and make sure `demo_art.py` is next to it.
2. **On Windows**, click the address bar in that File Explorer window, type `powershell` and press Enter. **On macOS or Linux**, open a terminal in that folder. You can also type `cd` followed by a space, drag the folder into the terminal and press Enter.
3. Paste each line below into the terminal and press Enter after each one.

```sh
python --version
ffmpeg -version
ffprobe -version
```

Look for a version number after each command. FFmpeg may also print a long list of settings.

- **Python** runs Frameproof. Install [Python 3.11 or newer](https://www.python.org/downloads/). If `python` is missing, try `py --version` on Windows or `python3 --version` on macOS and Linux. Use whichever command worked in place of `python` below.
- **FFmpeg** processes frames. **ffprobe** reads the clip's properties. If either command is missing, choose a [trusted FFmpeg build](https://ffmpeg.org/download.html) for your system that includes both programs. On Windows, look for **Windows builds**. Extract the tools into a folder separate from Frameproof.
- If Windows cannot find the programs, search Start for **Edit environment variables for your account**. Under user variables, select `Path`, then **Edit** and **New**. Add the full path of the `bin` folder containing both `.exe` files. Keep existing entries. Confirm the change and reopen PowerShell in the Frameproof folder. Try the three commands again.

## 2. Run the demo

Paste this line into the same window and wait for the report.

```sh
python -I -B -S frameproof.py demo demo
```

The first `demo` tells Frameproof to create an example. The second names the new folder. Open the `demo` folder and play the three files. They have a quiet test tone.

| File | What to look for | Expected result |
| --- | --- | --- |
| `source.mp4` | The three-second original with a caption near the bottom. | The reference for both edits. |
| `clear.mp4` | A box outlines the eclipse. The caption is visible. | `pass` under `clear`. |
| `covered.mp4` | A solid white rectangle hides the caption. | `fail` under `covered`. |

**If the top line of the report shows `"status": "ok"` and you see these two results, the demo worked.** The second edit deliberately covers the text. Its `fail` means Frameproof caught the change. Each edit has 48 frames.

## 3. Check one clip yourself

Start with the covered caption. Stay in the folder containing `frameproof.py`, one level above the `demo` folder.

```sh
python -I -B -S frameproof.py check demo/source.mp4 demo/covered.mp4 --start 12 --frames 48 --protect 64,1000,592,168
```

The original file comes first, then the edit. `--start 12 --frames 48` means the edit contains 48 frames beginning at source frame 12. Frame 0 of the edit lines up with frame 12 of the original.

`--protect 64,1000,592,168` selects the **caption area** to check. It does not draw on the video or fix an obstruction.

| Value | What to measure in pixels |
| --- | --- |
| `64` | Distance from the left edge of the frame to the box |
| `1000` | Distance from the top edge |
| `592` | Width of the box |
| `168` | Height of the box |

Look for `"below_threshold": 48` in the report. The area differed on all 48 frames. Replace `covered.mp4` with `clear.mp4` in that command. Expect `pass` and zero frames below the threshold.

## 4. Try your footage

1. Use trusted copies of two portrait MP4 files with matching dimensions and frame rates. Start with the same full-length clip before and after you added a graphic. Keep the speed and timing unchanged.
2. Put both files next to `frameproof.py`. Use `before.mp4` and `after.mp4` or substitute your file names below. Quote paths with spaces.
3. Open an original frame at its full resolution in your editor. Draw a selection just around the caption. Read its top-left coordinates, width and height. The four numbers below fit the 720 × 1280 demo. **Replace them with your own values.**

```sh
python -I -B -S frameproof.py check before.mp4 after.mp4 --protect 64,1000,592,168
```

4. If you trimmed the clip, add `--start` and `--frames` as in step 3. Cuts, zooms and speed changes can put different moments at the same frame index. Check each aligned segment separately.
5. Inspect `worst_frame` in the edit and `source_frame` in the original. Frame numbers start at zero. Add one if your editor starts at one. To find a time in seconds, divide the frame index by the frame rate. At 24 frames per second, frame 17 is about 0.71 seconds in.

## What the result means

- `pass` means all the selected areas were similar enough on every frame. The rest of the picture was outside the check.
- `fail` means at least one area fell below the similarity threshold or the clip properties differ. If you see `reason`, start by checking dimensions, frame rate, duration and audio layout.
- `minimum_ssim` is the lowest similarity score. Values closer to 1 indicate a closer match. The default threshold is 0.965. `below_threshold` counts frames below that value for each area.

Compression can lower the score. A tiny obstruction can go unnoticed inside a large box. Try a clean export without the new graphic first, then the version with it. Inspect the flagged frames yourself.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `can't open file` | Open the terminal in the folder containing `frameproof.py`. |
| `Destination already exists` | Frameproof keeps existing files. Run `python -I -B -S frameproof.py demo demo2` and replace `demo/` with `demo2/` in later commands. |
| `Add a trusted … executable` | Revisit step 1. Both tools must be in a separate folder listed by its absolute path in `PATH`. |
| `Expected X,Y,W,H` | Use four even integers, separated by commas without spaces. Keep the box inside the frame and at least 16 × 16 pixels. |
| Phone video is rejected | Check the format. Variable frame rates, HDR and display rotation metadata are unsupported. Try matched copies exported as H.264 SDR at a constant frame rate. |

<details>
<summary>Trim the demo and draw an outline</summary>

From the folder with `frameproof.py`, run these lines one at a time. The first creates `marked.mp4`. The second checks the caption area.

```sh
python -I -B -S frameproof.py edit demo/source.mp4 marked.mp4 --start 12 --frames 48 --mark 64,296,592,592 --color FFFFFF --stroke 6
python -I -B -S frameproof.py check demo/source.mp4 marked.mp4 --start 12 --frames 48 --protect 64,1000,592,168
```

`--mark` draws a rectangle for the whole segment. For a simple trim, leave out `--mark`, `--color` and `--stroke`. Color takes six hexadecimal digits without the hash sign. Use an even outline width less than half the shorter side of the rectangle. Zero or an omitted `--stroke` with `--mark` draws a solid fill.

</details>

<details>
<summary>Exact file requirements, options and exit codes</summary>

- Use a self-contained local MP4 starting with an `ftyp` box, up to 512 MiB and 180 seconds. One progressive portrait H.264 stream with even dimensions up to 1080 × 1920, square pixels and limited-range SDR yuv420p. Use constant timestamps starting at zero, 1–60 fps including 30000/1001.
- Optional continuous mono or stereo AAC at 44.1 or 48 kHz starting at zero. Audio and video durations must match within 50 ms. No other tracks. Editing re-encodes both streams. The checker validates audio timing and layout only. Listen for speech and sync.
- FFmpeg needs H.264 decoding, libx264, AAC, lavfi, drawbox and SSIM. The demo also uses PNG decoding and drawtext. If Segoe UI, Arial, DejaVu Sans and Liberation Sans are all unavailable, a pattern replaces the caption.
- Repeat `--protect` for up to four areas. `--threshold` sets the per-frame minimum above 0 and up to 1, default `0.965`. The comparison uses FFmpeg's combined SSIM score on original-sized crops.
- Exit code 0 means success, 1 means a comparison failed, 2 means invalid input, unavailable tools or an incomplete operation. Errors go to stderr. An incomplete check never passes.
- Run `python -B -S -m unittest -v` in the project folder for the tests. See [Contributing](CONTRIBUTING.md).

</details>

## Privacy and files

Choose trusted local copies and keep them unchanged during the check. Frameproof makes no uploads and writes no report file. Input uses local MOV/MP4 files with external track references disabled. Network paths, URLs, `..`, symlinks, reparse points and hard-linked inputs are rejected. Mounted network storage can look local. Use separate isolation for untrusted media.

Each tool process has a 240-second timeout. Exports use temporary storage beside the destination. POSIX filesystems need hard-link support. Interrupted runs may leave temporary files. Exports omit original metadata tags and chapters. Encoder tags, private material visible in the picture and voices may remain. Review the export before sharing. FFmpeg is installed and licensed separately.
