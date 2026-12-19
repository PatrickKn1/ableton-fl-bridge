# SPDX-License-Identifier: GPL-3.0-or-later
"""Takes personal details out of a preset saved in Ableton: python clean_preset.py SAVED.adg CLEAN.adg

FL Studio writes the licence holder's scrambled name into every project, and Ableton writes the folder a preset was saved in.
Run this on "FL Studio Bridge.adg" before it goes into the preset folder.
"""
import binascii
import gzip
import re
import sys

NAME_LIKE = re.compile(rb'(F\0L\0 \0S\0t\0u\0d\0i\0o\0 \0(?:[0-9.]\0)+\0\0.\x01?)\xc8([\x02-\x7f])', re.S)
# FL's scrambling turns "0000000..." into this; shifted by its place, each letter reads back as 0
NEUTRAL = [chr(48 + 26 - i) if 48 + 26 - i > 32 else chr(48 + 26) for i in range(64)]


def licence(project):
    """(start, length) of the scrambled name inside the project data."""
    hit = NAME_LIKE.search(project)
    if not hit:
        raise SystemExit('The licence name was not where it is expected, so this preset must not be published.')
    return hit.end(), hit[2][0]


def buffer_of(xml):
    hit = re.search(r'<Buffer>([\s0-9A-Fa-f]+)</Buffer>', xml)
    return hit, binascii.unhexlify(re.sub(r'\s', '', hit[1]))


def clean(xml):
    hit, project = buffer_of(xml)
    start, length = licence(project)
    name = ''.join(NEUTRAL[:length // 2 - 1]).encode('utf-16le') + b'\0\0'
    project = project[:start] + name + project[start + length:]                     # same length, so nothing else moves
    digits = binascii.hexlify(project).decode().upper()
    lines = '\n'.join(digits[i:i + 80] for i in range(0, len(digits), 80))
    xml = xml[:hit.start(1)] + '\n' + lines + '\n' + xml[hit.end(1):]
    return re.sub(r'(<(?:Path|RelativePath|OriginalPath|LivePackName|LivePackId) Value=")[^"]*[:\\/][^"]*"', r'\1"', xml)


if __name__ == '__main__':
    with gzip.open(sys.argv[1]) as f:
        text = f.read().decode('utf-8')
    text = clean(text)
    with open(sys.argv[2], 'wb') as raw, gzip.GzipFile('', 'wb', fileobj=raw, mtime=0) as f:
        f.write(text.encode('utf-8'))
    left = re.findall(r'Value="[^"]*(?:[A-Za-z]:[\\/]|Users)[^"]*"', text)
    print('cleaned, %d paths left' % len(left))
    sys.exit(bool(left))
