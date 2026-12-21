"""Windows VK to XKB keysyms for XTest and RemoteDesktop."""
_SYMS = {
    8: 0xff08, 9: 0xff09, 13: 0xff0d, 16: 0xffe1, 17: 0xffe3, 18: 0xffe9,
    20: 0xffe5, 27: 0xff1b, 32: 32, 33: 0xff55, 34: 0xff56, 35: 0xff57,
    36: 0xff50, 37: 0xff51, 38: 0xff52, 39: 0xff53, 40: 0xff54,
    44: 0xff61, 45: 0xff63, 46: 0xffff, 91: 0xffeb, 92: 0xffec,
    160: 0xffe1, 161: 0xffe2, 162: 0xffe3, 163: 0xffe4, 164: 0xffe9, 165: 0xffea,
    173: 0x1008ff12, 174: 0x1008ff11, 175: 0x1008ff13, 176: 0x1008ff17,
    177: 0x1008ff16, 179: 0x1008ff14,
    **{i: i for i in range(48, 58)}, **{i: i+32 for i in range(65, 91)},
    **{112+i: 0xffbe+i for i in range(24)}, **{96+i: 0xffb0+i for i in range(10)},
    **dict(zip([186,187,188,189,190,191,192,219,220,221,222], map(ord, ";=,-./\x60[\\]'"))),
}


def keysym(vk):
    if vk not in _SYMS:
        raise ValueError(f"Unsupported Linux key: {vk}")
    return _SYMS[vk]
