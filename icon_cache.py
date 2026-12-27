from hashlib import sha256

def icon_counts(directory):
    key = sha256(b'red-contrast-v2' + (directory / 'icons.json').read_bytes()).hexdigest()[:10]
    return directory / ('icons-' + key + '.json')

def hostile_rows(strip, rows):
    # Signed int16 RGB. Small chevrons occupy about 22 saturated pixels at 36 px row height.
    r, g, b = strip.transpose(2, 0, 1)
    mask = (r > 100) & (r - g > 65) & (r - b > 65)
    pixels = mask.reshape(rows, -1).sum(axis=1)
    return (pixels >= 12) & (pixels < 200)
