# -*- coding: utf-8 -*-
"""
ADS1115 ADC DIAGNOSTIC SCRIPT

Tests I2C connectivity and ADS1115 readings at multiple levels, from
low-level bus probing up to the full Adafruit library path.

Run from the PythonScripts directory:
    python3 test_adc.py

Each step prints PASS or FAIL with detail. If the Adafruit library
fails but the SMBus2 direct path works, data_logger.py will fall back
to the direct SMBus2 path automatically.
"""

import os
import sys
import time
import traceback

import shared_config as config


def _check(label, ok, detail=''):
    tag = 'PASS' if ok else 'FAIL'
    suffix = f': {detail}' if detail else ''
    print(f'  [{tag}] {label}{suffix}')
    return ok


# ── Header ────────────────────────────────────────────────────────────────────

print('=' * 60)
print('ADS1115 ADC Diagnostic')
print(f'  Target I2C address : 0x{config.ADC_ADDRESS:02X}')
print(f'  Solar channel      : A{config.SOLAR_VOLTAGE_CHANNEL}')
print(f'  Battery channel    : A{config.BATTERY_VOLTAGE_CHANNEL}')
print(f'  Gain               : {config.ADC_GAIN}')
print('=' * 60)

# ── Step 1: I2C bus device exists ─────────────────────────────────────────────

print('\nStep 1: I2C bus device')
i2c_dev = '/dev/i2c-1'
if not _check(f'{i2c_dev} exists', os.path.exists(i2c_dev)):
    print('  → Enable I2C: sudo raspi-config → Interface Options → I2C')
    sys.exit(1)

# ── Step 2: ADS1115 visible on bus (SMBus2 byte probe) ───────────────────────

print('\nStep 2: Device detected at target address')
try:
    import smbus2
    _have_smbus2 = True
    bus = smbus2.SMBus(1)
    try:
        bus.read_byte(config.ADC_ADDRESS)
        _check(f'Device present at 0x{config.ADC_ADDRESS:02X}', True)
    except OSError:
        _check(f'Device present at 0x{config.ADC_ADDRESS:02X}', False)
        print('  → Check wiring: SDA=GPIO2, SCL=GPIO3, VDD=3.3 V, GND=GND')
        bus.close()
        sys.exit(1)
    bus.close()
except ImportError:
    _have_smbus2 = False
    print('  [SKIP] smbus2 not installed — run: pip install smbus2')

# ── Step 3: SMBus2 direct register read ───────────────────────────────────────

print('\nStep 3: SMBus2 direct register read (config register 0x01)')
_smbus2_reads_ok = False
if _have_smbus2:
    try:
        bus = smbus2.SMBus(1)
        raw = bus.read_i2c_block_data(config.ADC_ADDRESS, 0x01, 2)
        val = (raw[0] << 8) | raw[1]
        bus.close()
        _check('Read 2 bytes from register 0x01', True, f'value=0x{val:04X}')
        _smbus2_reads_ok = True
    except Exception as e:
        _check('Read 2 bytes from register 0x01', False, str(e))
        print('  → I2C bus may need slower clock speed or hardware reset')
else:
    print('  [SKIP] smbus2 not installed')

# ── Step 4: SMBus2 voltage read (full conversion cycle) ───────────────────────

print('\nStep 4: SMBus2 full conversion read')
if _have_smbus2 and _smbus2_reads_ok:
    try:
        # Config register values for single-shot, gain 2/3 (±6.144 V), 128 SPS
        # [15]=OS=1  [14:12]=MUX  [11:9]=PGA=000  [8]=MODE=1  [7:5]=DR=100  [4:0]=0x03
        CONFIGS = {
            config.SOLAR_VOLTAGE_CHANNEL:   0xC183,  # AIN0-GND
            config.BATTERY_VOLTAGE_CHANNEL: 0xD183,  # AIN1-GND
        }
        VFSR = 6.144  # Full-scale voltage for gain 2/3

        def _smbus2_read_channel(ch):
            cfg = CONFIGS[ch]
            bus2 = smbus2.SMBus(1)
            # Write config register to start conversion
            bus2.write_i2c_block_data(config.ADC_ADDRESS, 0x01, [(cfg >> 8) & 0xFF, cfg & 0xFF])
            time.sleep(0.015)  # Wait for conversion (~8 ms for 128 SPS + margin)
            # Read conversion register (0x00)
            raw2 = bus2.read_i2c_block_data(config.ADC_ADDRESS, 0x00, 2)
            bus2.close()
            raw_val = (raw2[0] << 8) | raw2[1]
            # Interpret as signed 16-bit
            if raw_val >= 0x8000:
                raw_val -= 0x10000
            return raw_val * VFSR / 32767

        solar_adc  = _smbus2_read_channel(config.SOLAR_VOLTAGE_CHANNEL)
        battery_adc = _smbus2_read_channel(config.BATTERY_VOLTAGE_CHANNEL)

        solar_v   = solar_adc  * config.SOLAR_VOLTAGE_DIVIDER
        battery_v = battery_adc * config.BATTERY_VOLTAGE_DIVIDER

        _check('Solar channel read',   True, f'ADC={solar_adc:.4f} V  → actual={solar_v:.3f} V')
        _check('Battery channel read', True, f'ADC={battery_adc:.4f} V  → actual={battery_v:.3f} V')
    except Exception as e:
        _check('SMBus2 voltage read', False, str(e))
        traceback.print_exc()
else:
    print('  [SKIP] skipped — prerequisite steps failed or smbus2 unavailable')

# ── Step 5: Adafruit library imports ──────────────────────────────────────────

print('\nStep 5: Adafruit ADS1115 library imports')
_adafruit_imports_ok = False
try:
    import board
    import busio
    from adafruit_ads1x15.ads1115 import ADS1115
    from adafruit_ads1x15.analog_in import AnalogIn
    _check('board / busio / adafruit_ads1x15', True)
    _adafruit_imports_ok = True
except ImportError as e:
    _check('board / busio / adafruit_ads1x15', False, str(e))
    print('  → pip install adafruit-blinka adafruit-ads1x15')

# ── Step 6: Adafruit full init + read ─────────────────────────────────────────

print('\nStep 6: Adafruit ADS1115 initialisation and voltage read')
if _adafruit_imports_ok:
    i2c = None
    try:
        i2c = busio.I2C(board.SCL, board.SDA)
        ads = ADS1115(i2c, address=config.ADC_ADDRESS)
        ads.gain = config.ADC_GAIN
        _check('ADS1115 init + gain set', True)

        solar_ch   = AnalogIn(ads, config.SOLAR_VOLTAGE_CHANNEL)
        battery_ch = AnalogIn(ads, config.BATTERY_VOLTAGE_CHANNEL)

        solar_v   = solar_ch.voltage   * config.SOLAR_VOLTAGE_DIVIDER
        battery_v = battery_ch.voltage * config.BATTERY_VOLTAGE_DIVIDER

        _check('Solar channel read',   True, f'{solar_v:.3f} V')
        _check('Battery channel read', True, f'{battery_v:.3f} V')
    except Exception as e:
        _check('Adafruit init/read', False, str(e))
        traceback.print_exc()
        if _smbus2_reads_ok:
            print('\n  ⚠ Adafruit path failed but SMBus2 direct path works.')
            print('  data_logger.py will use the SMBus2 fallback automatically.')
        else:
            print('\n  ✗ Both paths failed — check I2C clock speed (/boot/config.txt):')
            print('    dtparam=i2c_arm=on,i2c_arm_baudrate=10000')
    finally:
        if i2c:
            try:
                i2c.deinit()
            except Exception:
                pass
else:
    print('  [SKIP] skipped — Adafruit imports unavailable')

# ── Summary ───────────────────────────────────────────────────────────────────

print('\n' + '=' * 60)
print('Done.')
