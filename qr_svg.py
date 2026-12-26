"""Zero-dependency QR Code SVG generator (ISO/IEC 18004, Byte mode, ECC-L, versions 1–6).
Handles URLs up to 134 bytes (e.g. local Wi-Fi phone upload links) with crisp quiet zone.
"""

# (total_codewords, ec_codewords_per_block, num_blocks, alignment_centers, byte_capacity_L)
# Per ISO/IEC 18004 Table 9 (ECC Level L).
_VERSIONS = {
    1: (26, 7, 1, [], 17),
    2: (44, 10, 1, [6, 18], 32),
    3: (70, 15, 1, [6, 22], 53),
    4: (100, 20, 1, [6, 26], 78),
    5: (134, 26, 1, [6, 30], 106),
    6: (172, 18, 2, [6, 34], 134),
}

# GF(256) exp/log tables with primitive polynomial 0x11d
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_gen(degree):
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_encode(data, ec_len):
    gen = _rs_gen(ec_len)
    rem = [0] * ec_len
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for j in range(ec_len):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


def _bch_format(data5):
    # Level L (01) << 3 | mask (3 bits) -> 15-bit BCH(15,5) masked with 0x5412
    d = data5 << 10
    gen = 0x537
    for i in range(4, -1, -1):
        if (d >> (i + 10)) & 1:
            d ^= gen << i
    return ((data5 << 10) | d) ^ 0x5412


def _make_codewords(payload_bytes):
    ver = None
    for v in sorted(_VERSIONS):
        if len(payload_bytes) <= _VERSIONS[v][4]:
            ver = v
            break
    if ver is None:
        raise ValueError('URL too long for compact QR code (max 134 bytes).')

    total_cw, ec_cw, n_blocks, _, _ = _VERSIONS[ver]
    data_cw = total_cw - ec_cw * n_blocks
    bits = []

    def push(val, n):
        for i in range(n - 1, -1, -1):
            bits.append((val >> i) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(payload_bytes), 8)  # Version 1–9 uses 8-bit count
    for b in payload_bytes:
        push(b, 8)
    # Terminator (up to 4 zeros)
    term = min(4, data_cw * 8 - len(bits))
    push(0, term)
    # Pad to byte boundary
    while len(bits) % 8:
        bits.append(0)
    data = [int(''.join(str(x) for x in bits[i:i + 8]), 2) for i in range(0, len(bits), 8)]
    pad_idx = 0
    while len(data) < data_cw:
        data.append(0xEC if pad_idx % 2 == 0 else 0x11)
        pad_idx += 1
    if n_blocks == 1:
        return ver, data + _rs_encode(data, ec_cw)
    blk_len = data_cw // n_blocks
    d_blocks = [data[i * blk_len:(i + 1) * blk_len] for i in range(n_blocks)]
    e_blocks = [_rs_encode(b, ec_cw) for b in d_blocks]
    out = []
    for i in range(blk_len):
        for b in d_blocks:
            out.append(b[i])
    for i in range(ec_cw):
        for b in e_blocks:
            out.append(b[i])
    return ver, out


def _place_finder(grid, func, r0, c0, size):
    for dr in range(-1, 8):
        for dc in range(-1, 8):
            r, c = r0 + dr, c0 + dc
            if 0 <= r < size and 0 <= c < size:
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                else:
                    dark = False
                grid[r][c] = 1 if dark else 0
                func[r][c] = True


def _place_alignment(grid, func, r0, c0):
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            dark = max(abs(dr), abs(dc)) in (0, 2)
            grid[r0 + dr][c0 + dc] = 1 if dark else 0
            func[r0 + dr][c0 + dc] = True


def _reserve_format(func, size):
    for i in range(9):
        if i != 6:
            func[8][i] = True
            func[i][8] = True
    for i in range(8):
        func[8][size - 1 - i] = True
    for i in range(7):
        func[size - 1 - i][8] = True
    func[size - 8][8] = True  # Dark module


def _write_format(grid, size, mask):
    fmt = _bch_format((0b01 << 3) | mask)  # ECC-L = 01
    bits = [(fmt >> i) & 1 for i in range(15)]
    # Top-left around finder
    coords_a = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
                (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    for i, (r, c) in enumerate(coords_a):
        grid[r][c] = bits[14 - i]
    # Top-right & bottom-left
    for i in range(7):
        grid[size - 1 - i][8] = bits[14 - i]
    grid[size - 8][8] = 1
    for i in range(8):
        grid[8][size - 8 + i] = bits[7 - i]


def _mask_bit(mask, r, c):
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _penalty(grid):
    n = len(grid)
    score = 0
    # Rule 1: runs of 5+
    for r in range(n):
        run = 1
        for c in range(1, n):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
    for c in range(n):
        run = 1
        for r in range(1, n):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
    # Rule 2: 2x2 blocks
    for r in range(n - 1):
        for c in range(n - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    # Rule 3: finder-like patterns
    p1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    p2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for r in range(n):
        row = grid[r]
        for c in range(n - 10):
            seg = row[c:c + 11]
            if seg == p1 or seg == p2:
                score += 40
    for c in range(n):
        for r in range(n - 10):
            seg = [grid[r + k][c] for k in range(11)]
            if seg == p1 or seg == p2:
                score += 40
    # Rule 4: dark ratio
    dark = sum(sum(row) for row in grid)
    pct = dark * 100 // (n * n)
    score += (abs(pct - 50) // 5) * 10
    return score


def encode_matrix(text):
    """Return 2D list of 0/1 modules for text (excluding quiet zone)."""
    payload = text.encode('utf-8')
    ver, codewords = _make_codewords(payload)
    size = 17 + 4 * ver
    base = [[0] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    _place_finder(base, func, 0, 0, size)
    _place_finder(base, func, 0, size - 7, size)
    _place_finder(base, func, size - 7, 0, size)

    # Alignment patterns
    centers = _VERSIONS[ver][3]
    for r in centers:
        for c in centers:
            if (r < 9 and c < 9) or (r < 9 and c > size - 10) or (r > size - 10 and c < 9):
                continue
            _place_alignment(base, func, r, c)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        base[6][i] = val
        func[6][i] = True
        base[i][6] = val
        func[i][6] = True

    _reserve_format(func, size)

    # Place data + EC bits in zigzag columns
    all_bits = []
    for cw in codewords:
        for b in range(7, -1, -1):
            all_bits.append((cw >> b) & 1)
    bi = 0
    c = size - 1
    up = True
    while c > 0:
        if c == 6:
            c -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                cc = c + dc
                if not func[r][cc]:
                    base[r][cc] = all_bits[bi] if bi < len(all_bits) else 0
                    bi += 1
        up = not up
        c -= 2

    best_score = None
    best_grid = None
    for mask in range(8):
        g = [row[:] for row in base]
        for r in range(size):
            for cc in range(size):
                if not func[r][cc] and _mask_bit(mask, r, cc):
                    g[r][cc] ^= 1
        _write_format(g, size, mask)
        sc = _penalty(g)
        if best_score is None or sc < best_score:
            best_score = sc
            best_grid = g
    return best_grid


def render_svg(text, box_px=220, border=4):
    """Return a clean white-background black-module SVG string."""
    mat = encode_matrix(text)
    n = len(mat)
    total = n + 2 * border
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{box_px}" height="{box_px}" shape-rendering="crispEdges" role="img" aria-label="Phone upload QR code">',
        f'<rect width="{total}" height="{total}" fill="#FFFFFF"/>',
    ]
    rects = []
    for r, row in enumerate(mat):
        for c, v in enumerate(row):
            if v:
                rects.append(f'M{c + border},{r + border}h1v1h-1z')
    parts.append(f'<path d="{"".join(rects)}" fill="#000000"/>')
    parts.append('</svg>')
    return ''.join(parts)
