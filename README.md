# AMD Radeon Pro W6800 Linux Optimization Scripts

Scripts for optimizing an AMD Radeon Pro W6800 in an LLM server environment. These tools prevent overheating and system instability on my production machine which runs Qwen3.5 35B at 60 t/s.

## Disclaimer

**These scripts were developed for my specific setup** — an LLM server with an AMD W6800 Pro that was prone to overheating and causing server reboots. Results may vary depending on your hardware, cooling, and workload. Use at your own risk and feel free to adapt them for your needs.

## What These Scripts Do

### `w6800-tune.sh`
Applies performance profile settings to the GPU:
- Sets ROCm profile to `COMPUTE` mode
- Sets performance level to `manual`
- Configures SCLK (core clock) levels

This is a **one-time** tuning script meant to run at boot time.

### `w6800-fan-curve.py`
A daemon that monitors GPU temperatures and adjusts fan speed dynamically using a junction-based temperature curve:

| Junction Temp (°C) | Fan Speed (%) |
|--------------------|---------------|
| 40.0               | 30            |
| 45.0               | 45            |
| 50.0               | 65            |
| 55.0               | 85            |
| 60.0               | 100           |

**Emergency behavior:**
- Junction ≥ 60°C or Edge ≥ 75°C → Fan forced to 100%
- After 5 failed temperature reads → Fan forced to 100% (failsafe)
- On graceful shutdown → Fan control returned to automatic

**Design rationale:**
- Uses smoothed temperature readings to avoid fan oscillation
- Asymmetric fan step thresholds (up: 1%, down: 4%) prevent rapid cycling
- Polls every 0.75 seconds for responsive thermal management

## Installation

### Prerequisites (Ubuntu 24.04)

```bash
sudo apt update
sudo apt install python3 rocm-utils
```

### Step 1: Copy Scripts

```bash
# Copy scripts to /usr/local/bin
sudo cp w6800-tune.sh /usr/local/bin/
sudo cp w6800-fan-curve.py /usr/local/bin/

# Make them executable
sudo chmod +x /usr/local/bin/w6800-tune.sh
sudo chmod +x /usr/local/bin/w6800-fan-curve.py
```

### Step 2: Install Systemd Services

```bash
# Copy service files to systemd directory
sudo cp w6800-tune.service /etc/systemd/system/
sudo cp w6800-fan-curve.service /etc/systemd/system/

# Reload systemd to recognize new services
sudo systemctl daemon-reload
```

### Step 3: Enable Services

```bash
# Enable tuning script at boot (runs once)
sudo systemctl enable w6800-tune.service

# Enable fan curve daemon (runs continuously)
sudo systemctl enable w6800-fan-curve.service
```

### Step 4: Verify Installation

```bash
# Check that services are recognized
systemctl list-unit-files | grep w6800

# Check ROCm SMI is available
rocm-smi --showtemp
```

## Usage

### Manual Control

**Run tuning once:**
```bash
sudo w6800-tune.sh
```

**Start fan curve daemon:**
```bash
sudo systemctl start w6800-fan-curve.service
```

**Stop fan curve daemon:**
```bash
sudo systemctl stop w6800-fan-curve.service
```

**Check status:**
```bash
sudo systemctl status w6800-fan-curve.service
```

### Logs

```bash
# View fan curve daemon logs
sudo journalctl -u w6800-fan-curve.service -f

# View tuning script logs
sudo journalctl -u w6800-tune.service
```

## Configuration

### Adjusting the Fan Curve

Edit `/usr/local/bin/w6800-fan-curve.py` and modify the `JUNCTION_CURVE` list:

```python
JUNCTION_CURVE = [
    (40.0, 30),   # (junction_temp_c, fan_percent)
    (45.0, 45),
    (50.0, 65),
    (55.0, 85),
    (60.0, 100),
]
```

### Adjusting Polling Interval

In the same file, change `POLL_SECONDS` (default: 0.75):

```python
POLL_SECONDS = 0.75
```

### Adjusting Emergency Limits

```python
EMERGENCY_JUNCTION_C = 60.0    # Junction temp trigger
EMERGENCY_EDGE_C = 75.0        # Edge temp trigger
```

## Troubleshooting

### Fan not responding

```bash
# Check if ROCm SMI can control fans
sudo rocm-smi -d 0 --setfan 50%

# Verify the service is running
sudo systemctl status w6800-fan-curve.service

# Check for permission issues
sudo cat /var/log/syslog | grep w6800
```

### ROCm SMI not found

```bash
# Install ROCm utilities
sudo apt install rocm-utils
```

### Service won't start

```bash
# Check service logs
sudo journalctl -u w6800-fan-curve.service -n 50

# Test the script manually
sudo /usr/local/bin/w6800-fan-curve.py
```

## Hardware Context

This setup was developed for:
- **GPU:** AMD Radeon Pro W6800
- **Environment:** LLM inference server
- **Problem:** GPU overheating causing system reboots
- **Solution:** Aggressive fan curve + compute profile tuning

## License

Use, modify, and distribute as needed. No warranty of any kind.
