"""The icons the window shows large, as vectors. Sizes are in points; the atlas holds them at twice that."""
DEFS = '''<defs>
<linearGradient id="steel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#e6e6e6"/><stop offset=".5" stop-color="#a5a5a5"/><stop offset="1" stop-color="#6f6f6f"/></linearGradient>
<linearGradient id="pale" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#b4b4b4"/></linearGradient>
<linearGradient id="dark" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8b8b8b"/><stop offset=".45" stop-color="#4a4a4a"/><stop offset="1" stop-color="#232323"/></linearGradient>
<radialGradient id="headL" cx=".36" cy=".3" r=".8"><stop offset="0" stop-color="#a4a4a4"/><stop offset=".55" stop-color="#6d6d6d"/><stop offset="1" stop-color="#474747"/></radialGradient>
<radialGradient id="headD" cx=".36" cy=".3" r=".8"><stop offset="0" stop-color="#858585"/><stop offset=".5" stop-color="#4a4a4a"/><stop offset="1" stop-color="#1f1f1f"/></radialGradient>
<linearGradient id="red" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f0675c"/><stop offset=".5" stop-color="#d9291f"/><stop offset="1" stop-color="#b01712"/></linearGradient>
<linearGradient id="blue" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2f66cf"/><stop offset=".5" stop-color="#5b90ec"/><stop offset="1" stop-color="#1f4db4"/></linearGradient>
<linearGradient id="green" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7ed957"/><stop offset="1" stop-color="#1c8a12"/></linearGradient>
<linearGradient id="yellow" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe45c"/><stop offset="1" stop-color="#d9a400"/></linearGradient>
<linearGradient id="crimson" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff5a4d"/><stop offset="1" stop-color="#b30d0d"/></linearGradient>
<linearGradient id="arc" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8fc0ee"/><stop offset="1" stop-color="#1e62b8"/></linearGradient>
<linearGradient id="shield" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8e8e8e"/><stop offset=".5" stop-color="#5a5a5a"/><stop offset="1" stop-color="#303030"/></linearGradient>
<linearGradient id="shieldR" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff8a80"/><stop offset=".5" stop-color="#d32020"/><stop offset="1" stop-color="#7f0a0a"/></linearGradient>
</defs>'''

CROSS = '<path d="M17.6 18.2 L20.6 15.4 L24.3 19.2 L28.1 15.4 L31 18.3 L27.2 22.1 L31 26 L28 28.9 L24.2 25.1 L20.4 28.9 L17.5 26 L21.3 22.1 Z" fill="url(#red)" stroke="#7d0f0b" stroke-width=".9" stroke-linejoin="round"/><path d="M19 18.2 L20.6 16.8 L24.3 20.4 L28.1 16.8 L29.5 18.2" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width=".8"/>'
MIC_D = '''<path d="M4.2 27.6 h9.5" stroke="#000" stroke-opacity=".22" stroke-width="2.4" stroke-linecap="round"/>
<path d="M3.6 23.4 L16 9.2 L20.6 13.4 L8.4 25.6 C6 27 3 26 3.6 23.4 Z" fill="url(#dark)" stroke="#262626" stroke-width="1"/>
<path d="M6 21.8 L16.2 10.6" stroke="#c9c9c9" stroke-width="1.4" stroke-opacity=".8"/><path d="M3.4 23.6 q-.8 3.4 3.4 3.2 l4.6 -1.6" fill="none" stroke="#6d6d6d" stroke-width="1.6"/>
<circle cx="20.8" cy="8.4" r="6.1" fill="url(#headD)" stroke="#1d1d1d" stroke-width=".9"/><ellipse cx="18.9" cy="5.9" rx="2.2" ry="1.5" fill="#fff" fill-opacity=".4"/>'''
WAVES = ''.join(f'<path d="M{a} {b} q{c} {d} 0 {e}" fill="none" stroke="{s}" stroke-width="{w}" stroke-linecap="round"/>' for a, b, c, d, e, s, w in [(13.2, 11.6, 3.2, 4.4, 8.8, '#4b4b4b', 2.4), (17.4, 8.8, 4.6, 7.2, 14.4, '#6b6b6b', 2.4), (21.8, 6, 6, 10, 20, '#8b8b8b', 2.5), (26.2, 3.2, 7.4, 12.8, 25.6, '#a9a9a9', 2.5)])
SPEAKER = '<rect x=".8" y="11.6" width="5.2" height="8.8" rx=".8" fill="url(#dark)" stroke="#222" stroke-width=".8"/><rect x="5.4" y="8.4" width="6" height="15.2" rx="1" fill="url(#steel)" stroke="#2c2c2c" stroke-width=".9"/><path d="M7 9.8 v12.4" stroke="#fff" stroke-opacity=".7"/>' + WAVES

PHONES = '<path d="M5.4 20.6 V16.4 A11.6 11.6 0 0 1 28.6 16.4 V20.6" fill="none" stroke="#262626" stroke-width="4.4"/><path d="M5.4 20.6 V16.4 A11.6 11.6 0 0 1 28.6 16.4 V20.6" fill="none" stroke="#8b8b8b" stroke-width="2.4"/><path d="M7.4 11.2 A10.8 10.8 0 0 1 17 5.4" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="1.1" stroke-linecap="round"/>' + ''.join(f'<rect x="{x}" y="16.8" width="8" height="12.6" rx="3" fill="url(#dark)" stroke="#1d1d1d" stroke-width="1"/><path d="M{x+2.2} 19.4 v6.4" stroke="#fff" stroke-opacity=".45" stroke-width="1.2" stroke-linecap="round"/>' for x in (2.2, 23.8))

def ball(c1, c2, c3, edge):
    return f'''<defs><radialGradient id="b" cx=".5" cy=".82" r=".85"><stop offset="0" stop-color="{c1}"/><stop offset=".55" stop-color="{c2}"/><stop offset="1" stop-color="{c3}"/></radialGradient>
<linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".78"/><stop offset="1" stop-color="#fff" stop-opacity=".06"/></linearGradient></defs>
<circle cx="16" cy="16" r="14.2" fill="url(#b)" stroke="{edge}" stroke-width="1.9"/><ellipse cx="16" cy="9.6" rx="9.6" ry="6.2" fill="url(#s)"/>'''

def tile(c1, c2, edge, glyph):
    """A glossy square with a white sign on it: what a channel is for."""
    return f'''<defs><linearGradient id="t" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient></defs>
<rect x="2" y="2" width="28" height="28" rx="6" fill="url(#t)" stroke="{edge}" stroke-width="1.6"/><path d="M4 14 V8.4 Q4 4 8.4 4 H23.6 Q28 4 28 8.4 V14 Q16 18.4 4 14 Z" fill="#fff" fill-opacity=".34"/>{glyph}'''
GREEN = ('#7fd45a', '#2c8f1c', '#1d5f12')
VOICE = '<path d="M7.6 13.2 h3.6 l5.4 -4.6 v14.8 l-5.4 -4.6 h-3.6 z" fill="#fff" stroke="#1d5f12" stroke-opacity=".55" stroke-width=".8" stroke-linejoin="round"/><path d="M19.4 12.6 q2.6 3.4 0 6.8 M22.4 10 q4.6 6 0 12" fill="none" stroke="#fff" stroke-width="2.1" stroke-linecap="round"/>'
NOTE = '<path d="M12.6 21.4 V9.6 L22.8 7.6 V19.2" fill="none" stroke="#fff" stroke-width="2.4" stroke-linejoin="round"/><path d="M12.6 12.8 L22.8 10.8" stroke="#fff" stroke-width="2.4"/><ellipse cx="10.4" cy="21.6" rx="3.2" ry="2.5" fill="#fff"/><ellipse cx="20.6" cy="19.6" rx="3.2" ry="2.5" fill="#fff"/>'
MOON = '<path d="M19.8 7.4 a9 9 0 1 0 5.4 13 a7.4 7.4 0 0 1 -5.4 -13 z" fill="#fff"/>'
PADLOCK = '<path d="M11.4 15 v-3 a4.6 4.6 0 0 1 9.2 0 v3" fill="none" stroke="#fff" stroke-width="2.6"/><rect x="8.8" y="14.4" width="14.4" height="10" rx="1.8" fill="#fff"/><circle cx="16" cy="19.2" r="1.9" fill="#a06a00"/>'
PLUS = '<path d="M21.4 17.6 h5.2 v4 h4 v5.2 h-4 v4 h-5.2 v-4 h-4 v-5.2 h4 z" fill="url(#green)" stroke="#fff" stroke-width="1.3"/>'
CROSS_S = '<path d="M20.4 18 L24 21.4 L27.6 18 L31 21.4 L27.4 24.8 L31 28.2 L27.6 31.4 L24 28 L20.4 31.4 L17 28.2 L20.6 24.8 L17 21.4 Z" fill="url(#red)" stroke="#fff" stroke-width="1.2"/>'
PENCIL = '<path d="M16.4 27 L26.8 14.4 L31 18 L20.4 30.6 L15.4 31.6 Z" fill="url(#yellow)" stroke="#5b4500" stroke-width="1.1" stroke-linejoin="round"/><path d="M26.8 14.4 l1.6 -1.8 l4.2 3.6 l-1.6 1.8 z" fill="#e8776c" stroke="#5a0a0a" stroke-width=".9"/>'
def bust(x, y, k, fill, edge): return f'<g transform="translate({x} {y}) scale({k})"><path d="M2 28 Q2 17.4 12 17.4 Q22 17.4 22 28 Z" fill="url(#{fill})" stroke="{edge}" stroke-width="1.5" stroke-linejoin="round"/><circle cx="12" cy="9.8" r="7" fill="url(#{fill})" stroke="{edge}" stroke-width="1.5"/><ellipse cx="10" cy="6.8" rx="3" ry="2" fill="#fff" fill-opacity=".5"/></g>'
RACK = ''.join(f'<rect x="3" y="{y}" width="26" height="8" rx="1.8" fill="url(#pale)" stroke="#4c5158" stroke-width="1.5"/><path d="M6.4 {y+4} h9.6" stroke="#6a7078" stroke-width="1.7"/><circle cx="25" cy="{y+4}" r="1.9" fill="{c}" stroke="#1d5f12" stroke-width=".7"/><circle cx="20.4" cy="{y+4}" r="1.5" fill="#9aa0a8"/>' for y, c in [(2.6, '#58d336'), (12, '#58d336'), (21.4, '#58d336')])
import math
def gear():
    p = []
    for i in range(8):
        a = i * math.pi / 4
        for r, d in ((10.6, -.24), (14.8, -.15), (14.8, .15), (10.6, .24)): p.append(f'{16 + r * math.cos(a + d):.2f} {16 + r * math.sin(a + d):.2f}')
    return f'<path d="M{" L".join(p)} Z" fill="url(#steel)" stroke="#3f4349" stroke-width="1.5" stroke-linejoin="round"/><circle cx="16" cy="16" r="8" fill="url(#pale)" stroke="#6d727a" stroke-width="1"/><circle cx="16" cy="16" r="4" fill="#f4f4f4" stroke="#3f4349" stroke-width="1.5"/>'

def wifi(n, col='#0b0b0b', off='#bdbdbd'):
    arcs = [('M11.4 21.6 a6.6 6.6 0 0 1 9.2 0', 2), ('M7.4 17 a12.4 12.4 0 0 1 17.2 0', 3), ('M3.2 12.2 a18.4 18.4 0 0 1 25.6 0', 4)]
    return f'<circle cx="16" cy="25.4" r="2.5" fill="{col if n >= 1 else off}"/>' + ''.join(f'<path d="{d}" fill="none" stroke="{col if n >= k else off}" stroke-width="3" stroke-linecap="butt"/>' for d, k in arcs)

ICONS = {
 # name: (points, view, body)
 'mic': (34, 33, MIC_D), 'mic_off': (34, 33, MIC_D + CROSS),
 'speaker': (34, 33, SPEAKER), 'speaker_off': (34, 33, SPEAKER + CROSS),
 'phones': (34, 34, PHONES), 'phones_off': (34, 34, PHONES + CROSS),
 'screen': (34, 34, '''<rect x="1.8" y="1.8" width="30.4" height="24" rx="1.4" fill="#fdfdfd" stroke="#141414" stroke-width="1.7"/><rect x="5.2" y="5.2" width="23.6" height="17" fill="url(#blue)" stroke="#2a2a2a" stroke-width="1.1"/>
<path d="M6 21.4 L22 6 H28 V12 L17 21.4 Z" fill="#fff" fill-opacity=".14"/><path d="M13.8 26 h6.4 v2.6 h-6.4 z" fill="#c9c9c9" stroke="#1a1a1a" stroke-width="1"/><path d="M9.4 32 q.4 -3.2 4 -3.2 h7.2 q3.6 0 4 3.2 z" fill="#f0f0f0" stroke="#141414" stroke-width="1.4" stroke-linejoin="round"/>'''),
 'camera': (40, 40, '''<path d="M31.4 9 L38.6 4.4 V19.4 L31.4 15.6 Z" fill="url(#steel)" stroke="#474747" stroke-width="1.2" stroke-linejoin="round"/><path d="M20 10 q0 -6.6 5 -6.6 h3 q3.4 0 3.4 4 v3" fill="none" stroke="#565656" stroke-width="3.4"/><path d="M20 10 q0 -6.6 5 -6.6 h3 q3.4 0 3.4 4" fill="none" stroke="#d4d4d4" stroke-width="1.2"/>
<path d="M10 13.6 L16.6 10.2 H32 q1.4 0 1.4 1.4 V28 q0 1.2 -1 1.8 L25.6 33.6 H10 Z" fill="url(#steel)" stroke="#474747" stroke-width="1.2" stroke-linejoin="round"/><path d="M18 14.2 h13" stroke="#fff" stroke-opacity=".7" stroke-width="1.6"/><path d="M18 14 v19" stroke="#5b5b5b" stroke-width="1" stroke-opacity=".7"/>
<ellipse cx="9.6" cy="23.6" rx="7.6" ry="10.4" fill="url(#steel)" stroke="#474747" stroke-width="1.2"/><ellipse cx="9" cy="23.6" rx="5.2" ry="7.6" fill="#4a4a4a" stroke="#d8d8d8" stroke-width="1"/><ellipse cx="9.4" cy="23.8" rx="3.4" ry="5.4" fill="#888"/>'''),
 'ball_off': (20, 32, ball('#2f7fd6', '#0f4ba0', '#062a66', '#0a2147')), 'ball_on': (20, 32, ball('#a8f1ff', '#22b4ee', '#0a6fb4', '#0b3f63')),
 'house': (18, 32, '<path d="M5.4 5 h4.6 v6 h-4.6 z" fill="#dcdcdc" stroke="#1f1f1f" stroke-width="1.4"/><path d="M5.6 16 V29.6 H26.4 V16 L16 5.8 Z" fill="url(#pale)" stroke="#242424" stroke-width="1.6"/><path d="M2 16.6 L16 3 L30 16.6" fill="none" stroke="#1f1f1f" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/><path d="M13.6 29.4 v-7 q0 -2.4 2.4 -2.4 q2.4 0 2.4 2.4 v7 z" fill="#2b2b2b"/>'),
 'bubble': (18, 34, '<path d="M4 3 h26 q2.4 0 2.4 2.4 v15.4 q0 2.4 -2.4 2.4 h-12 l-6.6 7.4 v-7.4 h-7.4 q-2.4 0 -2.4 -2.4 v-15.4 q0 -2.4 2.4 -2.4 z" fill="#f4f4f4" stroke="#5a6470" stroke-width="2"/><path d="M7 9 h20 M7 13 h20 M7 17 h13" stroke="#7a828c" stroke-width="2.2" stroke-dasharray="3.4 1.2"/>'),
 'smile': (20, 34, '<circle cx="17" cy="17" r="14.6" fill="#f6f6f6" stroke="#4d4d4d" stroke-width="2.6"/><ellipse cx="12" cy="13" rx="2" ry="3" fill="#2e2e2e"/><ellipse cx="22" cy="13" rx="2" ry="3" fill="#2e2e2e"/><path d="M8.6 19.8 q8.4 9.4 16.8 0" fill="none" stroke="#2e2e2e" stroke-width="2.4" stroke-linecap="round"/>'),
 'close': (20, 34, '<rect x="1.6" y="1.6" width="30.8" height="30.8" rx="4" fill="#fafafa" stroke="#555" stroke-width="2.2"/><path d="M9.6 9.4 L24.4 24.6 M24.4 9.4 L9.6 24.6" stroke="#0a0a0a" stroke-width="4.2"/>'),
 'down': (14, 28, '<path d="M9 2 h10 v11 h7 L14 26.4 L2 13 h7 z" fill="#7b7b7b" stroke="#fff" stroke-opacity=".6" stroke-width=".8"/>'),
 'in': (14, 28, '<path d="M9 2 h10 v11 h7 L14 26.4 L2 13 h7 z" fill="url(#green)" stroke="#1d6a14" stroke-width="1.2"/>'),
 'out': (14, 28, '<path d="M9 26 h10 v-11 h7 L14 1.6 L2 15 h7 z" fill="url(#arc)" stroke="#1a4a86" stroke-width="1.2"/>'),
 'drop': (11, 22, '<path d="M1 5.6 H21 L11 17 Z" fill="#0a0a0a"/>'), 'scroll_up': (11, 22, '<path d="M2 15.6 H20 L11 5.4 Z" fill="#4a4a4c"/>'), 'scroll_down': (11, 22, '<path d="M2 6.4 H20 L11 16.6 Z" fill="#4a4a4c"/>'),
 'sub_right': (9, 18, '<path d="M5 2.4 L13.4 9 L5 15.6 Z" fill="#101010"/>'), 'tick': (14, 28, '<path d="M4 14.6 L11 21.6 L24.4 5.4" fill="none" stroke="#1a2c56" stroke-width="4"/>'),
 'grip': (12, 24, ''.join(f'<rect x="{x}" y="{y}" width="3" height="3" fill="#b4b4b4"/>' for x, y in [(18, 6), (18, 12), (12, 12), (18, 18), (12, 18), (6, 18)])),
 'record': (18, 32, '<circle cx="16" cy="16" r="11" fill="url(#crimson)" stroke="#5a0a0a" stroke-width="1.6"/><ellipse cx="16" cy="11" rx="7" ry="4" fill="#fff" fill-opacity=".4"/>'),
 'phone': (26, 32, '<path d="M6 5 q2 -3 5 -1 l3 4.4 q1.2 2 -.6 3.6 l-2 1.8 q2.8 5 7.8 7.8 l1.8 -2 q1.6 -1.8 3.6 -.6 l4.4 3 q2 3 -1 5 q-4 3.4 -10 .4 q-9 -5 -12.4 -12.4 q-2.8 -6 .4 -10 z" fill="url(#green)" stroke="#1d6a14" stroke-width="1.4"/>'),
 'phone_down': (26, 32, '<path transform="rotate(135 16 16)" d="M6 5 q2 -3 5 -1 l3 4.4 q1.2 2 -.6 3.6 l-2 1.8 q2.8 5 7.8 7.8 l1.8 -2 q1.6 -1.8 3.6 -.6 l4.4 3 q2 3 -1 5 q-4 3.4 -10 .4 q-9 -5 -12.4 -12.4 q-2.8 -6 .4 -10 z" fill="url(#crimson)" stroke="#5a0a0a" stroke-width="1.4"/>'),
 'local_mute': (18, 33, SPEAKER + CROSS),
 'room': (20, 32, tile(*GREEN, VOICE)), 'room_music': (20, 32, tile('#c79be6', '#7439a8', '#46206a', NOTE)), 'room_quiet': (20, 32, tile('#a9b8cc', '#5d7290', '#3b4c65', MOON)), 'room_lock': (20, 32, tile('#ffd970', '#cf8f06', '#7a5200', PADLOCK)),
 'server': (24, 32, RACK), 'crown': (18, 32, '<path d="M3.4 25 L2 9.4 L9.6 15 L16 4.6 L22.4 15 L30 9.4 L28.6 25 Z" fill="url(#yellow)" stroke="#7a5200" stroke-width="1.6" stroke-linejoin="round"/><path d="M4 28 h24" stroke="#7a5200" stroke-width="3.6" stroke-linecap="round"/><path d="M4.4 27.6 h23.2" stroke="#ffd84a" stroke-width="1.6" stroke-linecap="round"/><circle cx="16" cy="19.6" r="2.4" fill="url(#crimson)" stroke="#7a0b0b" stroke-width=".8"/>'),
 'people': (18, 32, bust(11, 1, .9, 'steel', '#4c4c4c') + bust(-1, 4, 1, 'green', '#1d5f12')), 'invite': (30, 34, bust(0, 0, 1.12, 'green', '#1d5f12') + PLUS), 'settings': (30, 32, gear()),
 'picture': (18, 32, '<rect x="2" y="4" width="28" height="24" rx="2" fill="#fdfdfd" stroke="#4c5158" stroke-width="1.6"/><rect x="5" y="7" width="22" height="18" fill="#a9d6f7"/><path d="M5 25 L12.6 14.6 L18 21 L21.6 17 L27 25 Z" fill="url(#green)"/><circle cx="21.6" cy="11.6" r="2.6" fill="#ffd84a"/>'),
 'files': (18, 32, '<path d="M2.6 7 q0 -2.4 2.4 -2.4 h7 l3 3.4 h12 q2.4 0 2.4 2.4 v14.8 q0 2.4 -2.4 2.4 h-22 q-2.4 0 -2.4 -2.4 z" fill="#d9a72e" stroke="#7a5200" stroke-width="1.4"/><path d="M2.6 12.6 h26.8 v12.6 q0 2.4 -2.4 2.4 h-22 q-2.4 0 -2.4 -2.4 z" fill="url(#yellow)" stroke="#7a5200" stroke-width="1.4"/><path d="M4.4 14.4 h23" stroke="#fff" stroke-opacity=".7" stroke-width="1.4"/>'),
 'transcript': (18, 32, '<path d="M6 2.6 h14.4 l6.4 6.4 v18 q0 2.4 -2.4 2.4 h-18.4 q-2.4 0 -2.4 -2.4 v-22 q0 -2.4 2.4 -2.4 z" fill="#fdfdfd" stroke="#4c5158" stroke-width="1.6" stroke-linejoin="round"/><path d="M20.4 2.6 v6.4 h6.4" fill="#d3dae3" stroke="#4c5158" stroke-width="1.4" stroke-linejoin="round"/><path d="M8 13 h15 M8 17.4 h15 M8 21.8 h10" stroke="#3f78c2" stroke-width="2.2"/>'),
 'guide': (18, 32, ball('#8fc0ee', '#2f6fc4', '#12448c', '#0f3a78') + '<text x="16" y="23.4" font-family="Arial" font-weight="900" font-size="21" text-anchor="middle" fill="#fff">?</text>'),
 'bring': (18, 32, '<path d="M12 3 h8 v11 h7 L16 27 L5 14 h7 z" fill="url(#green)" stroke="#1d5f12" stroke-width="1.5" stroke-linejoin="round"/>'),
 'join': (18, 32, '<path d="M3 11.6 h12 V4.6 L29 16 L15 27.4 v-7 H3 z" fill="url(#green)" stroke="#1d5f12" stroke-width="1.5" stroke-linejoin="round"/>'),
 'new_room': (18, 32, tile(*GREEN, VOICE) + PLUS), 'edit_room': (18, 34, tile(*GREEN, VOICE) + PENCIL), 'drop_room': (18, 32, tile(*GREEN, VOICE) + CROSS_S),
 'edit_server': (18, 34, RACK + PENCIL), 'connect': (18, 32, RACK + PLUS), 'leave': (18, 32, RACK + CROSS_S), 'pencil': (18, 32, '<g transform="translate(-17.4 -13.6) scale(1.42)">' + PENCIL + '</g>'), 'friend': (18, 34, bust(0, 0, 1.12, 'green', '#1d5f12') + PLUS),
 'kick': (18, 32, bust(3, 0, 1.08, 'steel', '#4c4c4c') + CROSS_S), 'ban': (18, 32, '<circle cx="16" cy="16" r="12" fill="#fff" stroke="url(#crimson)" stroke-width="5"/><path d="M8 8 L24 24" stroke="#c81414" stroke-width="5"/>'),
 'find': (18, 32, '<path d="M20 20 L28 28" stroke="#4a3a2a" stroke-width="5.4" stroke-linecap="round"/><circle cx="13" cy="13" r="9.4" fill="#dff0fd" stroke="#4c5158" stroke-width="2.6"/><path d="M7.6 11 q1.6 -4 6 -4" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/>'),
 'stop': (18, 32, '<rect x="5" y="5" width="22" height="22" rx="3" fill="url(#crimson)" stroke="#5a0a0a" stroke-width="1.6"/><path d="M7 14 V9 Q7 7 9 7 H23 Q25 7 25 9 V14 Q16 17 7 14 Z" fill="#fff" fill-opacity=".34"/>'),
 'warning': (24, 32, '<path d="M16 3 L30.4 28.6 H1.6 Z" fill="url(#yellow)" stroke="#5b4500" stroke-width="2.2" stroke-linejoin="round"/><path d="M14 11.4 h4 l-1 9 h-2 z" fill="#1c1c1c"/><circle cx="16" cy="24.2" r="2.1" fill="#1c1c1c"/>'),
 'wrong': (16, 32, '<circle cx="16" cy="16" r="13.6" fill="url(#crimson)" stroke="#5a0a0a" stroke-width="1.8"/><path d="M4.6 13 Q6 4.6 16 4.6 Q26 4.6 27.4 13 Q16 18 4.6 13 Z" fill="#fff" fill-opacity=".3"/><path d="M10.6 10.6 L21.4 21.4 M21.4 10.6 L10.6 21.4" stroke="#fff" stroke-width="4" stroke-linecap="round"/>'),
 'poke': (24, 32, '<path d="M16 1.6 L19.4 8 L26 4.4 L25 11.6 L31 14.4 L25.6 18.6 L28.6 26 L21 24.4 L17.4 31 L13.6 24.6 L5.8 27.4 L7.6 19.6 L1 16 L7.2 12 L4.6 4.8 L12 8 Z" fill="url(#yellow)" stroke="#8a4300" stroke-width="1.6" stroke-linejoin="round"/><path d="M14.2 9.4 h4 l-.9 9 h-2.2 z" fill="#1c1c1c"/><circle cx="16.2" cy="21.6" r="2" fill="#1c1c1c"/>'),
 'update': (30, 32, '<circle cx="16" cy="16" r="13.6" fill="url(#arc)" stroke="#173a63" stroke-width="1.6"/><path d="M4.4 13 Q6 4.4 16 4.4 Q26 4.4 27.6 13 Q16 18 4.4 13 Z" fill="#fff" fill-opacity=".34"/><path d="M13 7.6 h6 v8 h5.4 L16 25 L7.6 15.6 H13 Z" fill="#fff" stroke="#173a63" stroke-opacity=".5" stroke-width="1" stroke-linejoin="round"/>'),
 'trash': (18, 32, '<path d="M7 9 h18 l-1.6 19 q-.2 2 -2 2 h-10.8 q-1.8 0 -2 -2 z" fill="url(#steel)" stroke="#4c4c4c" stroke-width="1.5"/><path d="M12.4 13 v12 M16 13 v12 M19.6 13 v12" stroke="#4c4c4c" stroke-width="1.5"/><path d="M5 8 h22 M12.6 7.6 V4 h6.8 V7.6" fill="none" stroke="#4c4c4c" stroke-width="2.4"/>'),
}
for n in range(5): ICONS[f'wifi_{n}'] = (22, 32, wifi(n))
for big, small in [('mic_off', 'mic_off_s'), ('speaker_off', 'speaker_off_s'), ('phones_off', 'phones_off_s'), ('mic', 'mic_s'), ('speaker', 'speaker_s'), ('screen', 'screen_s'), ('camera', 'camera_s')]:
    ICONS[small] = (20,) + ICONS[big][1:]
