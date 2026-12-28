"""Visual evidence tools. Python 3.10+, FFmpeg and ffprobe on PATH.
Use a subcommand's --help for options. Write new files only. Review clips are
silent SDR H.264 MP4 (libx264). Stills are PNG. Labels require drawtext.

Examples (after media.py):
  compare before.mp4 after.mp4 --labels Baseline Revision --timecode -o review.mp4
  montage "angles/*.png" --columns 3 --title "Jack fit" -o views.png
  annotate view.png --arrow 10 30 80 55 --box 60 35 40 40 -o detail.png
"""
import argparse
from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction
import glob
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def check(ok, message):
    if not ok:
        raise ValueError(message)


def run(*cmd, timeout=300):
    # At log level error, even a successful exit can hide a missing overlay.
    result = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
    if result.returncode or result.stderr.strip():
        reason = result.stderr.decode('utf8', errors='replace').strip()
        raise ValueError(f'{cmd[0]}: {reason or result.returncode}')
    return result.stdout


def doctor():
    """Report compiled support without opening capture devices or requesting permissions."""
    backend = {'win32': 'gdigrab', 'darwin': 'avfoundation'}.get(sys.platform, 'x11grab')
    missing = []
    versions = {'python': sys.version.split()[0]}
    if sys.version_info < (3, 10):
        missing.append('Python >= 3.10')
    for tool in ('ffmpeg', 'ffprobe'):
        if not shutil.which(tool):
            missing.append(tool)
            continue
        try:
            version = run(tool, '-version', timeout=5).decode(errors='replace')
            versions[tool] = version.splitlines()[0]
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
            missing.append(f'{tool}: {error}')

    features = {}
    if 'ffmpeg' in versions:
        for group, required in [('encoders', ['libx264', 'png']),
                                ('filters', ['drawtext', 'drawbox', 'overlay', 'xstack']),
                                ('devices', [backend])]:
            try:
                listing = run('ffmpeg', '-hide_banner', '-' + group, timeout=5)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                missing.append(f'{group}: {error}')
                continue
            names = set()
            for line in listing.decode(errors='replace').splitlines():
                fields = line.split()
                if len(fields) >= 2 and (group != 'devices' or 'D' in fields[0]):
                    names.update(fields[1].split(','))
            for name in required:
                features[name] = name in names
                if not features[name]:
                    missing.append(name)
    if backend == 'x11grab' and not os.environ.get('DISPLAY'):
        missing.append('DISPLAY for X11 capture')
    print(json.dumps(dict(versions=versions, features=features, capture_backend=backend,
                          capture_tested=False, missing=missing), indent=2))
    return int(bool(missing))


@dataclass
class Source:
    path: Path
    width: int
    height: int
    rate: Fraction
    times: list
    codec: str
    regular: bool

    @property
    def shape(self):
        return self.width, self.height, self.rate, len(self.times)

    def report(self):
        print(json.dumps(dict(path=str(self.path), codec=self.codec, width=self.width,
                              height=self.height, frames=len(self.times), fps=str(self.rate),
                              first_pts=float(self.times[0]), last_pts=float(self.times[-1]),
                              constant_rate=self.regular)))


def probe(path):
    fields = ('stream=width,height,sample_aspect_ratio,avg_frame_rate,time_base,codec_name:'
              'stream_side_data=rotation:frame=best_effort_timestamp')
    data = json.loads(run('ffprobe', '-v', 'error', '-select_streams', 'v:0',
                          '-show_entries', fields, '-of', 'json', path))
    check(data.get('frames'), f'No decodable picture in {path}')
    s = data['streams'][0]
    check(s.get('sample_aspect_ratio') in (None, '1:1', 'N/A'), 'Use square pixels')
    check(not any(d.get('rotation', 0) for d in s.get('side_data_list', [])),
          'Bake display rotation into the picture first')
    tick = Fraction(s['time_base'])
    times = [int(f['best_effort_timestamp']) * tick for f in data['frames']]
    check(all(a < b for a, b in zip(times, times[1:])), f'Non-increasing timestamps in {path}')
    rate = Fraction(s['avg_frame_rate']) if len(times) > 1 else Fraction(0)
    regular = bool(rate) and all(abs(t - times[0] - i / rate) <= tick for i, t in enumerate(times))
    return Source(path, s['width'], s['height'], rate, times, s['codec_name'], regular)


def inputs(patterns):
    paths = []
    for pattern in patterns:
        if Path(pattern).is_file():
            paths.append(Path(pattern).resolve())
        else:
            matches = sorted(glob.glob(pattern), key=lambda x: [
                int(p) if p.isdigit() else p for p in re.split(r'(\d+)', x)])
            check(matches, f'No files matching {pattern}')
            paths.extend(Path(p).resolve() for p in matches)
    return paths


def publish(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with src.open('rb') as reader, dest.open('xb') as writer:
        shutil.copyfileobj(reader, writer)


def render(out, args, expected=None, timeout=300):
    video = out.suffix.lower() == '.mp4'
    check(video or out.suffix.lower() == '.png', 'Choose .mp4 or .png')
    result = Path('result.mp4' if video else 'result.png')
    codec = ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '17', '-movflags', '+faststart']
    if not video:
        codec = ['-frames:v', '1', '-update', '1']
    run('ffmpeg', '-v', 'error', '-nostdin', '-xerror', '-n', *args, '-an', *codec,
        result, timeout=timeout)
    info = probe(result)
    if expected:
        check(info.shape == expected, f'Expected {expected}, decoded {info.shape}')
    if video:
        check(info.regular, 'Expected a constant-rate clip of at least two frames')
    publish(result, out)
    info.path = out
    info.report()


def sequence(a):
    pattern = a.pattern
    token = re.search(r'%(?:0[1-9]\d?)?d', pattern.name)
    check(token and pattern.name.count('%') == 1, 'Use a numbered pattern like frame-%04d.png')
    left, right = pattern.name[:token.start()], pattern.name[token.end():]
    rx = re.compile(re.escape(left) + r'(\d+)' + re.escape(right))
    numbers = sorted(int(m[1]) for p in pattern.parent.iterdir()
                     if (m := rx.fullmatch(p.name)) and pattern.name % int(m[1]) == p.name)
    check(len(numbers) >= 2 and numbers[-1] - numbers[0] + 1 == len(numbers),
          'Expected at least two consecutive numbered images, without gaps')
    first = probe(pattern.with_name(pattern.name % numbers[0]))
    args = ['-framerate', str(a.fps), '-start_number', str(numbers[0]), '-i', pattern]
    # Pad the outer edge only. The encoder needs even dimensions for 4:2:0.
    render(a.output, args + ['-vf', EVEN],
           (even(first.width), even(first.height), a.fps, len(numbers)))


def extract(a):
    info = probe(a.input)
    times = [t - info.times[0] for t in info.times]
    if a.at:
        check(all(0 <= t <= times[-1] for t in a.at),
              f'Requested time outside 0..{float(times[-1]):.6f} seconds')
        indices = sorted({bisect_left(times, t) for t in a.at})
    else:
        indices = [i for i, t in enumerate(times)
                   if i == 0 or t // a.every > times[i-1] // a.every]
    rule = '+'.join(f'eq(n,{i})' for i in indices)
    Path('select.txt').write_text(f"[0:v:0]select='{rule}'[frames]", encoding='ascii')
    run('ffmpeg', '-v', 'error', '-xerror', '-nostdin', '-n', '-i', a.input,
        '-filter_complex_script', 'select.txt', '-map', '[frames]', '-vsync', '0',
        '-start_number', '0', 'frame-%08d.png')
    check(len(list(Path().glob('frame-*.png'))) == len(indices), 'Incomplete extraction')
    a.output.mkdir(parents=True)
    for n, index in enumerate(indices):
        dst = a.output / f'frame-{index:08d}.png'
        publish(Path(f'frame-{n:08d}.png'), dst)
        print(f'{dst}  {float(times[index]):.6f}s')


EVEN = 'pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0'


def even(n):
    return n + n % 2


def record(a):
    check(0 < a.seconds <= 3600, 'Choose a duration in (0, 3600] seconds')
    opts = ['-framerate', str(a.fps)]
    vf = EVEN
    if a.region:
        x, y, w, h = a.region
        check(w > 0 and h > 0, 'Region width and height must be positive')
    if sys.platform == 'win32':
        check(a.screen is None, 'Use --desktop, --window or --region on Windows')
        if a.region:
            opts += ['-offset_x', str(x), '-offset_y', str(y), '-video_size', f'{w}x{h}']
        opts += ['-f', 'gdigrab', '-i', 'title=' + a.window if a.window else 'desktop']
    elif sys.platform == 'darwin':
        check(a.screen is not None, 'Supply --screen with an AVFoundation screen device index')
        if a.region:
            check(min(x, y) >= 0, 'Use nonnegative screen coordinates')
            vf = f'crop={w}:{h}:{x}:{y}:exact=1,' + vf
        opts += ['-f', 'avfoundation', '-capture_cursor', '1', '-i', f'{a.screen}:none']
    else:
        check('DISPLAY' in os.environ and not a.window and a.screen is None, 'Use X11 --desktop or --region')
        display = os.environ['DISPLAY']
        if a.region:
            opts += ['-video_size', f'{w}x{h}']
            display += f'+{x},{y}'
        opts += ['-f', 'x11grab', '-i', display]
    render(a.output, opts + ['-t', str(a.seconds), '-vf', vf, '-r', str(a.fps)],
           timeout=a.seconds + 60)

def arrows(width, height, segments):
    """Make one transparent overlay. The same source coordinates apply to every panel."""
    pixels = bytearray(width * height * 4)
    radius = max(1, min(width, height) // 240)

    def line(x, y, u, v):
        steps = max(1, math.ceil(max(abs(u-x), abs(v-y))))
        for n in range(steps + 1):
            cx, cy = round(x + (u-x)*n/steps), round(y + (v-y)*n/steps)
            lo, hi = max(0, cx-radius), min(width, cx+radius+1)
            if hi <= lo:
                continue
            for row in range(max(0, cy-radius), min(height, cy+radius+1)):
                start = (row * width + lo) * 4
                pixels[start:start+4*(hi-lo)] = b'\xff\xca\x28\xff' * (hi-lo)

    for x, y, u, v in segments:
        check(0 <= min(x,u) <= max(x,u) < width and 0 <= min(y,v) <= max(y,v) < height,
              'Arrow outside image')
        length = math.hypot(u-x, v-y)
        check(length, 'Arrow has zero length')
        k = min(.4, 10 * radius / length)
        dx, dy = (u-x)*k, (v-y)*k
        line(x, y, u, v)
        for side in (-.5, .5):
            line(u, v, u-dx+side*dy, v-dy-side*dx)
    header = f'P7\nWIDTH {width}\nHEIGHT {height}\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n'
    Path('arrows.pam').write_bytes(header.encode('ascii') + pixels)


BG = '0x131922'


def band(text, key, size, position, dynamic=False):
    check(text.strip() and '\n' not in text and '\r' not in text, 'Use nonempty one-line labels')
    file = Path(key + '.txt')
    file.write_text(text, encoding='utf8')
    h = 2 * size
    top = position == 'top'
    y = f'({h}-text_h)/2' if top else f'h-({h}+text_h)/2'
    font = 'fontfile=font.ttf:' if Path('font.ttf').exists() else ''
    mode = 'normal' if dynamic else 'none'
    return (f',pad=iw:ih+{h}:0:{h if top else 0}:color={BG},'
            f'drawtext={font}textfile={file}:expansion={mode}:fontsize={size}:'
            f'fontcolor=white:x=(w-text_w)/2:y={y}')


def compose(a):
    sources = [probe(p) for p in a.paths]
    first = sources[0]
    width, height, rate, count = first.shape
    video = count > 1
    n = len(sources)
    check(a.output.suffix.lower() == ('.mp4' if video else '.png'),
          'Use .mp4 for clips and .png for stills')
    check(not video or first.regular, 'Use a constant-rate clip')
    if a.command == 'montage':
        check(all(len(s.times) == 1 for s in sources), 'Montage takes stills only')
        width, height = max(s.width for s in sources), max(s.height for s in sources)
    else:
        check(all(s.shape == first.shape and s.regular == first.regular for s in sources),
              'Match dimensions, frame count and constant frame rate before comparison')
    cols = min(n, a.columns or math.ceil(math.sqrt(n)))
    rows = math.ceil(n / cols)
    labels = a.labels if a.labels is not None else [s.path.stem for s in sources]
    check(len(labels) == n, 'Supply one label per input')
    if a.font:
        shutil.copyfile(a.font, 'font.ttf')
    elif os.name == 'nt':
        default = Path(os.environ.get('WINDIR', '')) / 'Fonts/arial.ttf'
        if default.is_file():
            shutil.copyfile(default, 'font.ttf')
    size = a.font_size or max(12, min(48, width // 24, height // 14))
    # Leave space for the longest caption. Never crop an explicit label silently.
    needs = [] if a.no_labels else [(len(label), width) for label in labels]
    if a.title:
        needs.append((len(a.title), width * cols))
    counter = []
    if a.timecode:
        counter.append('%{pts:hms}')
    if a.frame_counter:
        counter.append('Frame %{n}')
    clock = '     '.join(counter)
    if clock:
        check(video, 'Time and frame counters require video')
        sample = clock.replace('%{pts:hms}', '00:00:00.000').replace('%{n}', str(count - 1))
        needs.append((len(sample), width * cols))
    for length, available in needs:
        if not a.font_size:
            size = min(size, max(10, available // (length + 1)))
        check(length * size <= available, 'Shorten captions, reduce --font-size or use --no-labels')
    cell_h = height + (0 if a.no_labels else 2 * size)
    args, graph = [], []
    for i, (s, label) in enumerate(zip(sources, labels)):
        args += ['-i', s.path]
        index = i * 2 if a.arrow else i
        panel = f'[{index}:v:0]setpts=PTS-STARTPTS,setsar=1,format=rgba'
        for x, y, w, h in a.box:
            check(0 <= x < x+w <= s.width and 0 <= y < y+h <= s.height, 'Box outside image')
            panel += f',drawbox={x}:{y}:{w}:{h}:color=0xffca28:t=2'
        if a.arrow:
            check((s.width, s.height) == (width, height), 'Match panel sizes for shared arrows')
            if i == 0:
                arrows(width, height, a.arrow)
            args += ['-i', 'arrows.pam']
            panel += f'[base{i}];[base{i}][{2*i+1}:v]overlay=format=rgb'
        panel += f',pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={BG}'
        if not a.no_labels:
            panel += band(label, f'label{i}', size, a.position)
        graph.append(panel + f'[p{i}]')
    grid = ''.join(f'[p{i}]' for i in range(n))
    if n > 1:
        layout = '|'.join(f'{i%cols*width}_{i//cols*cell_h}' for i in range(n))
        grid += f'xstack=inputs={n}:layout={layout}:fill={BG}:shortest=1,'
    grid += 'null'
    w, h = width * cols, cell_h * rows
    if a.title:
        grid += band(a.title, 'title', size, 'top')
        h += 2 * size
    if clock:
        grid += band(clock, 'clock', size, 'bottom', True)
        h += 2 * size
    if video:
        grid += ',' + EVEN
        w, h = even(w), even(h)
    graph.append(grid + '[out]')
    args += ['-filter_complex', ';'.join(graph), '-map', '[out]']
    if video:
        args += ['-r', str(rate)]
    render(a.output, args, (w, h, rate, count))

def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('Expected a positive integer')
    return number


def parser():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)

    def command(name, help_text, output=None):
        p = sub.add_parser(name, help=help_text, description=help_text)
        if output:
            p.add_argument('-o', '--output', type=Path, required=True, help=f'New {output}')
        return p

    command('doctor', 'Check dependencies and capture backend without recording. Exit 1 if anything is missing.')
    p = command('inspect', 'Report dimensions, codec, frame count, timestamps and cadence as JSON lines.')
    p.add_argument('inputs', nargs='+')
    p = command('record', 'Record an explicit screen, window or region without audio. Up to one hour.', 'MP4')
    p.add_argument('--seconds', required=True, type=float)
    p.add_argument('--fps', type=Fraction, default=Fraction(30), help='Capture rate (default 30)')
    p.add_argument('--desktop', action='store_true', help='Entire Windows or X11 desktop')
    p.add_argument('--window', help='Exact Windows window title')
    p.add_argument('--screen', type=int, help='macOS AVFoundation screen device index, optionally with --region')
    p.add_argument('--region', nargs=4, type=int, metavar=('X','Y','W','H'), help='Capture rectangle in pixels (Windows, X11 or with macOS --screen)')
    p = command('encode', 'Encode a contiguous numbered sequence. Pad odd sizes at the right and bottom.', 'MP4')
    p.add_argument('pattern', type=Path, help='Example: frame-%%04d.png')
    p.add_argument('--fps', type=Fraction, required=True, help='Source rate, e.g. 30000/1001')
    p = command('extract', 'Save the first frame at or after each time, once per source frame.', 'directory of PNGs')
    p.add_argument('input', type=Path)
    times = p.add_mutually_exclusive_group(required=True)
    times.add_argument('--at', type=Fraction, nargs='+', help='Seconds from first frame')
    times.add_argument('--every', type=Fraction, help='Interval in seconds, starting at zero')
    for name, count, help_text in [
        ('annotate', 1, 'Label a still or constant-rate clip. Coordinates use original pixels.'),
        ('compare', 2, 'Place two matched stills or constant-rate clips side by side. Align the events first.'),
        ('montage', '+', 'Arrange stills at native size. Quote globs for natural numeric order.')]:
        p = command(name, help_text, 'PNG' if name == 'montage' else 'PNG or silent MP4')
        p.add_argument('inputs', nargs=count)
        if name == 'montage':
            p.add_argument('--columns', type=positive, help='Default: near-square grid')
        else:
            p.add_argument('--timecode', action='store_true', help='Elapsed HH:MM:SS.mmm')
            p.add_argument('--frame-counter', action='store_true', help='Zero-based frame number')
        labels = p.add_mutually_exclusive_group()
        labels.add_argument('--label' if count == 1 else '--labels', dest='labels', nargs=count,
                            help='One short caption per input, default filename stems')
        labels.add_argument('--no-labels', action='store_true', help='Omit panel captions')
        p.add_argument('--title', help='Overall heading')
        p.add_argument('--position', choices=['top','bottom'], default='top', help='Panel caption band outside picture (default top)')
        p.add_argument('--font-size', type=positive, help='Text height in pixels')
        p.add_argument('--font', type=Path, help='TTF font for consistent rendering across machines')
        p.add_argument('--box', type=int, nargs=4, action='append', default=[],
                       metavar=('X','Y','W','H'), help='Highlight rectangle on each input, repeatable')
        p.add_argument('--arrow', type=int, nargs=4, action='append', default=[],
                       metavar=('X1','Y1','X2','Y2'), help='Point from first to second coordinate, repeatable')
        p.set_defaults(columns=None, timecode=False, frame_counter=False)
    return cli


def main():
    cli = parser()
    a = cli.parse_args()
    if a.command == "doctor":
        raise SystemExit(doctor())
    try:
        if hasattr(a, 'inputs'):
            a.paths = inputs(a.inputs)
        if a.command == 'inspect':
            for path in a.paths:
                probe(path).report()
            return
        if a.command == 'record':
            targets = [a.desktop, bool(a.window), a.screen is not None, a.region and a.screen is None]
            check(sum(map(bool, targets)) == 1, 'Choose one capture target. Only --screen allows --region')
        if a.command in ('record', 'encode'):
            check(a.fps > 0 and a.output.suffix.lower() == '.mp4', 'Use positive fps and an MP4 path')
        if a.command == 'extract':
            check(a.at or a.every > 0, 'Use a positive interval')
        if a.command in ('annotate', 'compare'):
            check(len(a.paths) == len(a.inputs), 'Give each panel one file')
        for key, value in vars(a).items():
            if isinstance(value, Path):
                setattr(a, key, value.absolute())
        check(not a.output.exists(), f'Output already exists: {a.output}')
        original = Path.cwd()
        with tempfile.TemporaryDirectory() as work:
            try:
                os.chdir(work)
                {'record': record, 'extract': extract, 'encode': sequence}.get(a.command, compose)(a)
            finally:
                os.chdir(original)
    except (OSError, ValueError, KeyError, ZeroDivisionError, subprocess.SubprocessError) as error:
        cli.error(str(error))


if __name__ == '__main__':
    main()
