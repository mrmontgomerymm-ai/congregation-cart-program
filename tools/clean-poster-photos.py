"""Clean up phone photos of the event posters.

Two faults to fix:
  * a broad shine across the sheet, which shows up as the lighting sloping
    from one corner to another;
  * a ragged bright edge where the photo caught past the poster.

The shine is removed by dividing out a heavily blurred copy of the lightness,
which is what the uneven lighting looks like with the artwork blurred away.
The detail is untouched because only very low frequencies are corrected.
"""
import cv2, numpy as np, glob, os, subprocess, sys

OUT_W = 700


def trim_border(img, max_frac=0.03):
    """Drop the bright paper edge the photo caught past the poster.

    Only a clearly brighter-than-the-picture run starting at the very edge is
    taken, and only while it is unbroken. Judging edge lines against their
    neighbours instead ate into flat areas of the artwork.
    """
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = g.shape
    ref = float(np.median(g)) + 35.0

    def scan(lines, limit):
        cut = 0
        for i in range(limit):
            if lines[i] <= ref:
                break
            cut = i + 1
        return cut

    rows, cols = g.mean(axis=1), g.mean(axis=0)
    ly, lx = int(h * max_frac), int(w * max_frac)
    top, bot = scan(rows, ly), scan(rows[::-1], ly)
    left, right = scan(cols, lx), scan(cols[::-1], lx)
    pad = max(1, int(round(min(h, w) * 0.003)))
    return (img[top + pad:h - bot - pad, left + pad:w - right - pad],
            (top, bot, left, right))


def deshine(img, strength=0.85):
    """Even out the lighting without dulling the artwork.

    The shine is taken off by subtracting how far the local lighting sits from
    the middle, rather than dividing by it. Division scales bright pixels down
    hardest, which turned the white titles grey, since they sit inside the
    glare. The white point is then put back explicitly.
    """
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    L = lab[:, :, 0].astype(np.float32)

    # The lighting is smooth, so a small copy carries it exactly and a wide
    # blur on the full frame is needlessly slow.
    sc = 240.0 / max(img.shape[:2])
    small = cv2.resize(L, (0, 0), fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), max(small.shape) / 6.0)
    bg = cv2.resize(small, (L.shape[1], L.shape[0]), interpolation=cv2.INTER_CUBIC)

    # Highlights are spared. White titles sit inside the glare, and correcting
    # them by the same amount as their surroundings is what turned them grey:
    # the paper is white whatever the light is doing to it.
    corr = (bg - float(np.median(bg))) * strength
    keep = np.clip((L - 185.0) / 55.0, 0.0, 1.0)      # 0 below 185, 1 above 240
    out = L - corr * (1.0 - keep)

    # Restore white and black so the sheet reads as printed, not as photographed.
    lo, hi = np.percentile(out, (0.1, 99.5))
    if hi > lo + 1:
        out = (out - lo) * (255.0 / (hi - lo))
    lab[:, :, 0] = np.clip(out, 0, 255).astype(np.uint8)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


def process(src, dst, render_dpi=100):
    tmp = '/tmp/_pg'
    subprocess.run(['pdftoppm', '-png', '-r', str(render_dpi), '-f', '1', '-l', '1',
                    '-singlefile', src, tmp], check=True)
    img = cv2.imread(tmp + '.png')
    cropped, cuts = trim_border(img)
    cleaned = deshine(cropped)
    h, w = cleaned.shape[:2]
    out = cv2.resize(cleaned, (OUT_W, int(h * OUT_W / w)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(dst, out, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return cuts, out.shape[:2], os.path.getsize(dst)


if __name__ == '__main__':
    for f in sorted(glob.glob('/mnt/user-data/uploads/*mvp*.pdf')):
        pid = os.path.basename(f).split('-', 1)[1].replace('.pdf', '')
        dst = f'clean-{pid}.jpg'
        cuts, shape, size = process(f, dst)
        print(f'{pid:12s} trimmed t/b/l/r={cuts}  {shape[1]}x{shape[0]}  {size//1024}KB')
