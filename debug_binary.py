"""Debug: decode demo_qsl_v3.qis2 byte by byte"""
import sys

with open('demo_qsl_v3.qis2', 'rb') as f:
    raw = f.read()
data = raw[4:]
print(f'Total payload bytes: {len(data)}\n')

i = 0
inst = 0
while i < len(data):
    b = data[i]
    family = (b >> 6) & 3
    subclass = (b >> 4) & 3
    mop_sub = (b >> 3) & 7

    if family == 0:
        dim_h = data[i+1] if i+1 < len(data) else 0
        dim_l = data[i+2] if i+2 < len(data) else 0
        dim = (dim_h << 8) | dim_l
        names = {0:'LOAD/QWT', 1:'FFT/QQT', 2:'IFFT/QFT', 3:'QRD/ENERGY/MATH'}
        print(f'  inst[{inst:2d}] @{i:3d}: QOP {names.get(subclass,"?")} subclass={subclass} dim={dim} (4 bytes)')
        i += 4
    elif family == 1:
        wop_sub = (b >> 4) & 3
        names = {0:'WCONV', 1:'WATT', 2:'WPOOL', 3:'WMIX'}
        print(f'  inst[{inst:2d}] @{i:3d}: WOP {names.get(wop_sub,"?")} subclass={wop_sub} (2 bytes)')
        i += 2
    elif family == 2:
        names = {0:'MRT', 1:'MQX', 2:'MCL', 3:'MMV', 4:'WCONV2D', 5:'WPOOL2D', 6:'WNORM2D'}
        if mop_sub in (4,5,6):
            rows = data[i+2] if i+2 < len(data) else 0
            cols = data[i+3] if i+3 < len(data) else 0
            kps = data[i+4] if i+4 < len(data) else 0
            print(f'  inst[{inst:2d}] @{i:3d}: MOP {names.get(mop_sub,"?")} subclass={mop_sub} {rows}x{cols} kps={kps} (5 bytes)')
            i += 5
        else:
            print(f'  inst[{inst:2d}] @{i:3d}: MOP {names.get(mop_sub,"?")} subclass={mop_sub} (4 bytes)')
            i += 4
    elif family == 3:
        top_sub = (b >> 4) & 3
        if top_sub == 3:
            sys_op = b & 0xF
            names = {0:'NOOP', 1:'SYNC', 2:'NUKE', 3:'DUMP', 4:'HALT', 5:'PROBE', 6:'CHECK', 7:'FLUSH'}
            print(f'  inst[{inst:2d}] @{i:3d}: SYS {names.get(sys_op, "?SYS")} op={sys_op} (1 byte)')
            i += 1
        elif top_sub == 1:
            addr_hi = b & 0xF
            addr_lo = data[i+1] if i+1 < len(data) else 0
            dim_h = data[i+2] if i+2 < len(data) else 0
            dim_l = data[i+3] if i+3 < len(data) else 0
            addr = (addr_hi << 8) | addr_lo
            dim = (dim_h << 8) | dim_l
            print(f'  inst[{inst:2d}] @{i:3d}: TMR addr=0x{addr:04x} dim={dim} (4 bytes)')
            i += 4
        elif top_sub == 0:
            dir_ = (b >> 3) & 1
            q = b & 7
            print(f'  inst[{inst:2d}] @{i:3d}: TTC dir={dir_} q={q} (1 byte)')
            i += 1
        elif top_sub == 2:
            q = b & 0x3F
            print(f'  inst[{inst:2d}] @{i:3d}: TQC q={q} (1 byte)')
            i += 1
        else:
            print(f'  inst[{inst:2d}] @{i:3d}: TOP? subclass={top_sub} (1 byte)')
            i += 1
    inst += 1
print(f'\nTotal: {inst} instructions, {i} bytes consumed')