# CoinLake

ระบบสะสมข้อมูลตลาดคริปโตจาก Binance ลง ClickHouse สำหรับนักพัฒนา นักวิเคราะห์
และเทรดเดอร์ชาวไทยที่ต้องการเก็บข้อมูลไว้กับตัวเอง ตรวจสอบย้อนหลังได้ และไม่ต้อง
พึ่งหน้าเว็บของผู้ให้บริการเพียงอย่างเดียว

> CoinLake ใช้ Binance Public API จึงไม่ต้องใช้ Binance API Key และไม่มีคำสั่ง
> ซื้อขายเงินจริง ระบบนี้เป็นโครงสร้างพื้นฐานด้านข้อมูล ไม่ใช่บอททำกำไรหรือคำแนะนำ
> การลงทุน

## CoinLake เอาไปใช้ทำอะไรได้บ้าง

### ใช้งานได้ทันที

- เก็บแท่งเทียน Binance Spot และ USDT-M Futures ลง ClickHouse อัตโนมัติ
- เก็บ Funding Rate และ Open Interest ของตลาด Futures
- เติมข้อมูลย้อนหลัง และไล่ซ่อมช่วงข้อมูลที่ขาดจากเวลาล่าสุดที่มีอยู่
- เปิดกราฟจากข้อมูลใน ClickHouse ผ่านหน้าเว็บที่รันในเครื่อง
- สลับดู Spot/Futures และกรอบเวลา `15m`, `1h`, `4h`, `1d`
- เปิดดู EMA, Volume, RSI, Supertrend, ADX/DMI และ MACD
- ตรวจสอบความสด ช่วงเวลาที่ครอบคลุม และจำนวนเหรียญด้วย SQL

### ใช้เป็นฐานสำหรับพัฒนาต่อ

- เขียน Market Scanner เพื่อคัดเหรียญตามเงื่อนไขของตัวเอง
- ทำ Backtest จากแท่งปิด โดยควบคุมเรื่อง look-ahead bias ได้เอง
- วิเคราะห์ราคาและ Volume ระหว่าง Spot กับ Futures
- วิเคราะห์ Price + Open Interest + Funding เพื่อแยกแรงเปิดสถานะใหม่กับแรงปิดสถานะ
- ทำระบบแจ้งเตือน, รายงาน, API ภายใน หรือเชื่อมเครื่องมือ BI ที่อ่าน ClickHouse ได้
- สร้างชุดข้อมูลสำหรับงานวิจัยเชิงสถิติหรือ Machine Learning

ฟังก์ชันในหัวข้อ “พัฒนาต่อ” ยังไม่ได้รวมเป็นระบบสำเร็จรูปใน repository นี้
CoinLake เตรียมข้อมูลต้นทางที่ตรวจสอบได้ให้เท่านั้น

## ข้อมูลที่รองรับ

| รายการ | รายละเอียด |
|---|---|
| Exchange | Binance |
| Spot | คู่ที่มี Quote Asset เป็น USDT และเปิด Spot Trading |
| Futures | USDT-M Perpetual ที่มีสถานะ `TRADING` |
| OHLCV | `15m`, `1h`, `4h`, `1d` |
| Futures เพิ่มเติม | Funding Rate และ Open Interest |
| OI Period | `1h`, `4h`, `1d` |
| เวลา | UTC ระดับ millisecond ใน ClickHouse |
| Storage | ClickHouse database `altcoin` |
| หน้าเว็บ | Next.js ที่ `http://localhost:3210` |

ระบบบันทึกเฉพาะแท่งที่ปิดแล้ว แท่งปัจจุบันที่ยังวิ่งอยู่จะไม่ถูกเขียนลงฐานข้อมูล
เพื่อลดสัญญาณหลอกจากข้อมูลที่ยังเปลี่ยนแปลงได้

## ภาพรวมการทำงาน

```text
Binance Public APIs
        │
        ▼
Python collectors
  ├─ ค้นหารายชื่อเหรียญที่ยังซื้อขายได้
  ├─ ดึงข้อมูลย้อนหลังหรือเดินหน้าจากข้อมูลล่าสุด
  └─ ตัดแท่งที่ยังไม่ปิดออก
        │
        ▼
ClickHouse: altcoin
  ├─ symbols
  ├─ ohlcv
  ├─ futures_funding
  └─ futures_open_interest
        │
        ▼
Next.js API แบบอ่านอย่างเดียว
        │
        ▼
หน้า Market Terminal ใน Browser
```

## โครงสร้างโครงการ

```text
coinlake/
├─ README.md
└─ v1/
   ├─ altcoin_scanner/   # ตัวเก็บ Spot/Futures และ ClickHouse client
   ├─ sql/init.sql       # Schema สำหรับสร้าง database และตาราง
   ├─ tests/             # ชุดทดสอบ collector
   ├─ web/               # Next.js market terminal
   ├─ Dockerfile
   ├─ docker-compose.yml
   └─ .env.example       # ตัวอย่าง config ที่ไม่มีรหัสผ่านจริง
```

## สิ่งที่ต้องมี

- Git
- Docker และ Docker Compose
- ClickHouse ที่ collector ติดต่อได้
- Node.js รุ่น LTS ปัจจุบัน หากต้องการเปิดหน้าเว็บ
- Python หากต้องการรัน collector หรือ tests นอก Docker

ไฟล์ `docker-compose.yml` นี้ไม่ได้สร้าง ClickHouse ให้ จึงต้องมี ClickHouse อยู่แล้ว
และต้องตั้ง `CLICKHOUSE_HOST` ให้เป็นชื่อ host หรือ address ที่มองเห็นได้จากใน
container โดย `127.0.0.1` ภายใน container หมายถึงตัว container เอง

## เริ่มใช้งาน

### 1. Clone โครงการ

```sh
git clone https://github.com/jaturapornchai/coinlake.git
cd coinlake/v1
```

### 2. สร้างตารางใน ClickHouse

นำไฟล์ [`v1/sql/init.sql`](v1/sql/init.sql) ไปรันหนึ่งครั้งกับ ClickHouse ที่จะใช้
ตัวอย่างสำหรับ ClickHouse ที่อยู่ในเครื่องเดียวกัน:

```sh
clickhouse-client --multiquery < sql/init.sql
```

Schema ปัจจุบันสร้าง database ชื่อ `altcoin` หน้าเว็บก็อ่านจากชื่อนี้โดยตรง
จึงควรใช้ค่าเดิม เว้นแต่จะแก้ schema และ query ของหน้าเว็บให้ตรงกันทั้งหมด

### 3. สร้างไฟล์ตั้งค่า

Linux/macOS:

```sh
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

แก้เฉพาะไฟล์ `.env` ในเครื่อง ห้าม commit ไฟล์นี้ขึ้น Git

| ตัวแปร | ค่าเริ่มต้น | ใช้ทำอะไร |
|---|---:|---|
| `CLICKHOUSE_HOST` | `127.0.0.1` | Host ที่ collector เข้าถึง ClickHouse ได้ |
| `CLICKHOUSE_PORT` | `8123` | ClickHouse HTTP port |
| `CLICKHOUSE_USER` | `default` | ผู้ใช้ ClickHouse |
| `CLICKHOUSE_PASSWORD` | ว่าง | รหัสผ่าน ClickHouse |
| `CLICKHOUSE_DATABASE` | `altcoin` | Database สำหรับ collector |
| `BINANCE_FUTURES_BASE_URL` | Binance Futures public API | เปลี่ยน endpoint เมื่อจำเป็น |
| `BINANCE_FUTURES_DELAY_MS` | `300` | ระยะพักระหว่าง Futures requests |
| `BINANCE_SPOT_BASE_URL` | Binance Spot data API | Spot public endpoint |
| `BINANCE_SPOT_DELAY_MS` | `250` | ระยะพักระหว่าง Spot requests |
| `BINANCE_SPOT_WORKERS` | `2` | จำนวน Spot workers |

อย่าใส่ Binance API Key เพราะ collector ไม่ได้ใช้ private endpoint

### 4. ตรวจ config และสร้าง image

```sh
docker compose --env-file .env config --quiet
docker build -t tread-futures-collector:latest .
```

### 5. เปิดระบบสะสมข้อมูล

```sh
docker compose up -d futures-fast futures-slow spot-binance-fast spot-binance-slow
docker compose ps
docker compose logs -f
```

อย่าดูเฉพาะสถานะ `running` ควรอ่าน log เพื่อยืนยันว่าแต่ละรอบดึงและเขียนข้อมูล
สำเร็จจริง

## Collector แต่ละตัวทำอะไร

| Service | รอบทำงาน | ข้อมูล |
|---|---:|---|
| `futures-fast` | ทุก 15 นาที | Futures `15m`, `1h` |
| `futures-slow` | ทุก 1 ชั่วโมง | Futures `4h`, `1d`, Funding และ OI |
| `spot-binance-fast` | ทุก 15 นาที | Spot `15m`, `1h` |
| `spot-binance-slow` | ทุก 1 ชั่วโมง | Spot `4h`, `1d` |

`futures-slow` ตรวจช่องว่าง OI ย้อนหลังสูงสุด 29 วันวันละครั้งตามขอบเขตที่
collector กำหนด ส่วน Docker log ถูกจำกัดขนาดไว้เพื่อลดความเสี่ยง disk เต็ม

ควรรัน collector เพียงชุดเดียวต่อฐานข้อมูล ไม่ควรเปิด scheduler อีกชุดให้เขียน
ตารางเดียวกันพร้อมกันโดยไม่จำเป็น

## เติมข้อมูลย้อนหลัง

### Spot ทั้งตลาด

Service สำหรับ Spot backfill จะเดินย้อนจากข้อมูลล่าสุดไปหาแท่งเก่าที่สุดที่ API
ยังให้ดาวน์โหลด:

```sh
docker compose --profile backfill up spot-binance-backfill
```

### ทดสอบ Futures เพียงเหรียญเดียว

เมื่อต้องการรันผ่าน Python โดยตรง ให้ติดตั้ง dependency ก่อน:

```sh
python -m pip install -r requirements.txt
python -m altcoin_scanner.futures_backfill --klines --symbols BTCUSDT --intervals 1h --max-pages-per-symbol 1
```

เติมข้อมูลเดินหน้าจากแท่งล่าสุดที่มี:

```sh
python -m altcoin_scanner.futures_backfill --klines --symbols BTCUSDT --intervals 1h --forward --max-pages-per-symbol 1
```

ตรวจ OI gaps โดยยังไม่เขียนข้อมูล:

```sh
python -m altcoin_scanner.futures_backfill --repair-oi-gaps --periods 1h,4h,1d --repair-lookback-days 29 --dry-run
```

ดูตัวเลือกทั้งหมดได้จาก:

```sh
python -m altcoin_scanner.futures_backfill --help
python -m altcoin_scanner.spot_backfill --help
```

การ backfill ทั้งตลาดอาจใช้เวลานานและชน rate limit ได้ ควรเริ่มจากเหรียญเดียว
และหนึ่งหน้าข้อมูลก่อนเสมอ

## เปิด Market Terminal

```sh
cd web
npm ci
npm run dev
```

เปิด <http://localhost:3210>

หน้าเว็บรองรับ:

- กราฟแท่งเทียนและ Quote Volume
- สลับ Binance Spot กับ USDT-M Futures
- กรอบเวลา `15m`, `1h`, `4h`, `1d`
- EMA 7, 25, 50, 99 และ 200
- RSI 14 พร้อมระดับ 30/70
- Supertrend ค่าเริ่มต้น ATR 10 และ Multiplier 3
- ADX 14 พร้อม `+DI` และ `-DI`
- MACD 12/26/9
- Crosshair, Fullscreen และจำค่าหน้าจอไว้ใน Local Storage

หน้าเว็บดึงข้อมูลจาก ClickHouse ผ่าน Next.js ฝั่ง server และไม่ได้ส่งรหัสผ่าน
ClickHouse ไปยัง browser แต่หน้าเว็บยังไม่มีระบบล็อกอิน จึงไม่ควรเปิด port 3210
ออก Internet โดยตรง

สำหรับ production build:

```sh
npm run build
npm run start
```

## ตารางใน ClickHouse

| ตาราง | เนื้อหา | Primary ordering key |
|---|---|---|
| `altcoin.symbols` | รายชื่อเหรียญ สถานะ และเวลาที่พบ | exchange, market, symbol |
| `altcoin.ohlcv` | แท่งเทียนและ Volume | exchange, market, symbol, interval, open_time |
| `altcoin.futures_funding` | Funding Rate และ Mark Price | exchange, symbol, funding_time |
| `altcoin.futures_open_interest` | OI แยกตาม period | exchange, symbol, period, timestamp |

ราคาและ Volume ใน `ohlcv` ใช้ `Decimal(38,18)` ส่วนเวลาเก็บเป็น UTC ตารางใช้
`ReplacingMergeTree` เพื่อให้การเขียนซ้ำด้วย key เดิมแทนข้อมูลรุ่นเก่าได้ เมื่อ
ต้องการผลที่หักข้อมูลซ้ำแน่นอนในทันที ให้ query ด้วย `FINAL`

## SQL ตัวอย่าง

### ดูตลาดที่เหรียญหนึ่งมีอยู่

```sql
SELECT exchange, market, symbol, quote_asset, status, last_seen_at
FROM altcoin.symbols FINAL
WHERE base_asset = 'BTC'
ORDER BY exchange, market, symbol;
```

### ดูแท่งล่าสุด

```sql
SELECT open_time, open, high, low, close, volume, quote_volume
FROM altcoin.ohlcv FINAL
WHERE market = 'um_futures'
  AND symbol = 'BTCUSDT'
  AND interval = '1h'
ORDER BY open_time DESC
LIMIT 20;
```

### ตรวจความสดและจำนวนเหรียญ

```sql
SELECT
    market,
    interval,
    countDistinct(symbol) AS symbols,
    max(open_time) AS latest_open_time
FROM altcoin.ohlcv
GROUP BY market, interval
ORDER BY market, interval;
```

### ตรวจข้อมูลหลาย version ที่รอ merge

```sql
SELECT
    count() AS physical_rows,
    uniqExact(exchange, market, symbol, interval, open_time) AS unique_keys,
    count() - uniqExact(exchange, market, symbol, interval, open_time)
        AS versions_waiting_for_merge
FROM altcoin.ohlcv
WHERE open_time >= now('UTC') - INTERVAL 2 DAY;
```

ค่ามากกว่าศูนย์ไม่ได้แปลว่าข้อมูลเสียเสมอไป เพราะ `ReplacingMergeTree` merge
ข้อมูลเบื้องหลังตามเวลา การอ่านเชิงวิเคราะห์ที่ต้องการค่าล่าสุดควรใช้ `FINAL`

### ดู Open Interest ล่าสุด

```sql
SELECT timestamp, sum_open_interest, sum_open_interest_value
FROM altcoin.futures_open_interest FINAL
WHERE symbol = 'BTCUSDT' AND period = '1h'
ORDER BY timestamp DESC
LIMIT 24;
```

## หลักการรักษาคุณภาพข้อมูล

- บันทึกเฉพาะแท่งที่ปิดแล้ว
- เก็บค่าที่ Binance ส่งมา ไม่สร้างค่าทดแทนขึ้นเอง
- ฟิลด์ที่ต้นทางไม่ส่งให้เก็บเป็น `NULL` ไม่ใช่เลขศูนย์
- เวลาในฐานข้อมูลเป็น UTC
- Forward catch-up เริ่มต่อจาก timestamp ล่าสุดที่มี
- Backfill สามารถรันซ้ำได้โดยใช้ key เดิมและ `ReplacingMergeTree`
- รายชื่อเหรียญมาจาก Exchange Info ของ Binance ไม่ใช้รายชื่อ hardcode

การมีข้อมูลในฐานข้อมูลไม่ได้ยืนยันว่าข้อมูลสดเสมอ ควรตรวจ `max(open_time)` และ
log ของ collector ก่อนนำข้อมูลไปสร้างสัญญาณหรือ Backtest

## ตรวจสุขภาพระบบ

```sh
docker compose ps
docker compose logs --tail 200 futures-fast futures-slow
docker compose logs --tail 200 spot-binance-fast spot-binance-slow
```

ตรวจอย่างน้อย 4 เรื่อง:

1. Container ทำงานอยู่
2. Log รอบล่าสุดไม่มี error
3. `max(open_time)` ของแต่ละตลาดและ timeframe ขยับตามรอบ
4. จำนวน symbol ไม่ลดลงผิดปกติ

## ทดสอบก่อนแก้หรือ deploy

Collector tests:

```sh
python -m pytest tests -q
```

ตรวจ Docker Compose โดยไม่เปิด service:

```sh
docker compose --env-file .env.example config --quiet
```

ตรวจหน้าเว็บ:

```sh
cd web
npm ci
npm run build
```

## ปัญหาที่พบบ่อย

| อาการ | จุดที่ควรตรวจ |
|---|---|
| Container running แต่ข้อมูลไม่ใหม่ | ดู `docker compose logs` และ `max(open_time)` |
| ต่อ ClickHouse ไม่ได้จาก Docker | ตรวจว่า `CLICKHOUSE_HOST` มองเห็นได้จากใน container |
| หน้าเว็บไม่มีกราฟ | ตรวจ `.env`, ตาราง `altcoin.ohlcv` และ API ที่ `/api/klines` |
| เห็นแท่งล่าสุดช้ากว่าตลาด | ระบบเก็บเฉพาะแท่งปิดและรันตามรอบที่กำหนด |
| มีหลาย physical rows ต่อ key | อ่านด้วย `FINAL` และรอ background merge |
| OI เก่าซ่อมไม่ได้ | แหล่งข้อมูลย้อนหลังมีขอบเขตจำกัด; ตัวซ่อมใช้ช่วงสูงสุด 29 วัน |
| Disk โตเร็ว | ตรวจ ClickHouse retention/partition, Docker logs และจำนวน writer |

## ความปลอดภัย

- เก็บรหัสผ่านไว้ใน `v1/.env` เท่านั้น ไฟล์นี้ถูก ignore จาก Git
- ห้าม commit API key, token, password, private IP, production path หรือไฟล์ log
- ไม่ต้องใส่ Binance API Key เพราะระบบใช้ public endpoint
- อย่าเปิด ClickHouse HTTP port หรือหน้าเว็บออก Internet โดยไม่มี firewall,
  authentication และ TLS
- สำหรับ production ควรแยก ClickHouse user สำหรับ collector กับ user แบบ
  read-only ของหน้าเว็บ และให้สิทธิ์เท่าที่จำเป็น
- ตรวจไฟล์ที่จะ push ทุกครั้ง โดยเฉพาะ `.env`, log, dump และ state file

## ข้อจำกัดปัจจุบัน

- รองรับเฉพาะ Binance Spot USDT และ Binance USDT-M Perpetual
- ไม่มี Gate.io, Bitkub, DEX หรือ exchange อื่นใน public version นี้
- ไม่มีระบบส่งคำสั่งซื้อขายจริง
- ไม่มีระบบรับประกันกำไรหรือเลือกเหรียญให้อัตโนมัติ
- ไม่มีระบบ login/permission สำหรับหน้าเว็บ
- ไม่ได้ติดตั้ง ดูแล หรือสำรอง ClickHouse ให้โดยอัตโนมัติ
- ความสดของข้อมูลขึ้นกับ Binance API, network, rate limit และสถานะ collector

## คำเตือน

ข้อมูลและ indicator ใช้เพื่อการศึกษาและวิจัยเท่านั้น ผลย้อนหลังไม่รับประกันผลใน
อนาคต ผู้ใช้ต้องตรวจสอบข้อมูล ค่าธรรมเนียม Slippage Funding และความเสี่ยงด้วย
ตัวเองก่อนนำไปใช้กับเงินจริง
