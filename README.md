# 🌐 Edge-Based Network Quality Analyser

An edge-based network monitoring tool built using Python to monitor internet connectivity, measure network performance and identify outages.

## 🚀 Features

- Real-time network monitoring
- Network latency measurement
- DNS response-time monitoring
- HTTP response monitoring
- Jitter measurement
- Packet-loss monitoring using TCP probes
- Network quality score generation
- Network outage reporting
- SQLite-based local data storage

## 🛠️ Technologies Used

- Python
- SQLite
- Git & GitHub

## 📋 Requirements

- Python 3
- Windows, Linux or Raspberry Pi
- Internet connection for network monitoring

No third-party Python packages required.

## ⚙️ Installation

Clone the repository:

```bash
git clone https://github.com/kiranxdev/Edge-Based-Network-Quality-Analyser.git
```

Open the project folder:

```bash
cd Edge-Based-Network-Quality-Analyser
```

## ▶️ Usage

Start live network monitoring:

```bash
python netquality.py monitor --interval 5
```

Generate a network quality report:

```bash
python netquality.py report --minutes 60
```

Press `Ctrl + C` to stop live monitoring.

## 📊 Sample Output

```text
Network quality, last 60 min

Score:          76/100 (Good)
Latency:        p50 56ms | p95 131ms
Jitter:         27.6ms
Packet loss:    0.0%
DNS avg:        13ms
HTTP success:   100%

Outages: 0
```

*Sample output from a monitoring session.*

## 👨‍💻 Developer

**Kiran H Biradar**

GitHub: https://github.com/kiranxdev

---

⭐ If you find this project interesting, consider giving it a star!
