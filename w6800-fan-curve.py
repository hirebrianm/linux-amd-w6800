#!/usr/bin/env python3
import json
import signal
import subprocess
import sys
import time

ROCM_SMI = "/usr/bin/rocm-smi"
GPU_DEVICE = "0"

# Junction-based curve for an overheating-prone LLM server.
# Format: (junction_temp_c, fan_percent)
JUNCTION_CURVE = [
    (40.0, 30),
    (45.0, 45),
    (50.0, 65),
    (55.0, 85),
    (60.0, 100),
]

# Polling / control behavior
POLL_SECONDS = 0.75
SMOOTHING_ALPHA = 0.30
MIN_FAN_STEP_UP = 1
MIN_FAN_STEP_DOWN = 4
READ_FAIL_MAX = 5
FAILSAFE_FAN_PCT = 100

# Hard emergency limits
EMERGENCY_JUNCTION_C = 60.0
EMERGENCY_EDGE_C = 75.0

running = True
last_fan_pct = None
smoothed_junction = None
read_fail_count = 0


def on_signal(signum, frame):
    global running
    running = False


signal.signal(signal.SIGINT, on_signal)
signal.signal(signal.SIGTERM, on_signal)


def run_cmd(args):
    return subprocess.run(args, capture_output=True, text=True)


def get_metrics():
    """
    Returns:
        (edge_temp, junction_temp, memory_temp, current_fan_pct)
    or:
        (None, None, None, None) on failure
    """
    res = run_cmd([ROCM_SMI, "-d", GPU_DEVICE, "--showtemp", "--showfan", "--json"])
    if res.returncode != 0:
        sys.stderr.write("ERROR: rocm-smi metrics call failed\n")
        if res.stderr:
            sys.stderr.write(res.stderr + "\n")
        if res.stdout:
            sys.stderr.write(res.stdout + "\n")
        return None, None, None, None

    try:
        data = json.loads(res.stdout)
        card = data[f"card{GPU_DEVICE}"]

        edge = float(card["Temperature (Sensor edge) (C)"])
        junction = float(card["Temperature (Sensor junction) (C)"])
        memory = float(card["Temperature (Sensor memory) (C)"])
        fan_pct = int(round(float(card["Fan speed (%)"])))

        return edge, junction, memory, fan_pct
    except Exception as e:
        sys.stderr.write(f"ERROR: failed parsing metrics JSON: {e}\n")
        sys.stderr.write(f"RAW JSON: {res.stdout}\n")
        return None, None, None, None


def interpolate_curve(temp_c):
    """
    Piecewise-linear interpolation between JUNCTION_CURVE points.
    """
    if temp_c <= JUNCTION_CURVE[0][0]:
        return JUNCTION_CURVE[0][1]
    if temp_c >= JUNCTION_CURVE[-1][0]:
        return JUNCTION_CURVE[-1][1]

    for i in range(len(JUNCTION_CURVE) - 1):
        t1, f1 = JUNCTION_CURVE[i]
        t2, f2 = JUNCTION_CURVE[i + 1]
        if t1 <= temp_c <= t2:
            ratio = (temp_c - t1) / (t2 - t1)
            return int(round(f1 + ratio * (f2 - f1)))

    return JUNCTION_CURVE[-1][1]


def set_fan_pct(pct):
    pct = max(0, min(100, int(pct)))
    cmd = [ROCM_SMI, "-d", GPU_DEVICE, "--setfan", f"{pct}%"]
    res = run_cmd(cmd)

    if res.returncode != 0:
        sys.stderr.write(f"ERROR: failed to set fan to {pct}%\n")
        if res.stderr:
            sys.stderr.write(res.stderr + "\n")
        if res.stdout:
            sys.stderr.write(res.stdout + "\n")
        return False

    return True


def reset_fans():
    run_cmd([ROCM_SMI, "-d", GPU_DEVICE, "--resetfans"])


def main():
    global last_fan_pct, smoothed_junction, read_fail_count

    print("Starting W6800 fan curve daemon")
    print(f"GPU device: {GPU_DEVICE}")
    print(f"Poll interval: {POLL_SECONDS}s")
    print("Curve points:")
    for temp, fan in JUNCTION_CURVE:
        print(f"  junction {temp:.1f}C -> fan {fan}%")
    print(
        f"Emergency override: junction >= {EMERGENCY_JUNCTION_C}C "
        f"or edge >= {EMERGENCY_EDGE_C}C => 100%"
    )

    while running:
        edge, junction, memory, current_fan_pct = get_metrics()

        if edge is None:
            read_fail_count += 1
            sys.stderr.write(f"WARNING: failed reading metrics ({read_fail_count}/{READ_FAIL_MAX})\n")
            if read_fail_count >= READ_FAIL_MAX:
                if last_fan_pct != FAILSAFE_FAN_PCT:
                    if set_fan_pct(FAILSAFE_FAN_PCT):
                        print(f"FAILSAFE: forcing fan to {FAILSAFE_FAN_PCT}%")
                        last_fan_pct = FAILSAFE_FAN_PCT
            time.sleep(POLL_SECONDS)
            continue

        read_fail_count = 0

        if smoothed_junction is None:
            smoothed_junction = junction
        else:
            smoothed_junction = (
                (SMOOTHING_ALPHA * junction)
                + ((1.0 - SMOOTHING_ALPHA) * smoothed_junction)
            )

        if junction >= EMERGENCY_JUNCTION_C or edge >= EMERGENCY_EDGE_C:
            target_fan_pct = 100
            reason = "emergency"
        else:
            target_fan_pct = interpolate_curve(smoothed_junction)
            reason = "curve"

        if last_fan_pct is None:
            # Seed from actual current fan
            last_fan_pct = current_fan_pct

        change = target_fan_pct - last_fan_pct
        should_write = (
            change >= MIN_FAN_STEP_UP or
            change <= -MIN_FAN_STEP_DOWN
        )

        if should_write:
            if set_fan_pct(target_fan_pct):
                print(
                    f"mode={reason} "
                    f"edge={edge:.1f}C junction={junction:.1f}C memory={memory:.1f}C "
                    f"smooth_junction={smoothed_junction:.1f}C "
                    f"fan {last_fan_pct}% -> {target_fan_pct}%"
                )
                last_fan_pct = target_fan_pct

        time.sleep(POLL_SECONDS)

    print("Stopping daemon, returning fan control to automatic")
    reset_fans()


if __name__ == "__main__":
    main()
