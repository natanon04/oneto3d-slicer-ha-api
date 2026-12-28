# Oneto3D Slicer (สำรอง)

ประเมินราคาและแปลง STEP แทนเครื่อง Ubuntu เมื่อ Ubuntu ช้าหรือล่ม เว็บเป็นคนเลือกเครื่องเอง

**ต้องมี:** Home Assistant OS บนเครื่อง Intel/AMD, RAM 8GB ขึ้นไป และพื้นที่ว่าง 15GB

## ติดตั้ง

### 1. เพิ่ม repository ใน Home Assistant

หน้า add-on store กดเมนูมุมขวาบน > Repositories แล้วใส่

```
https://github.com/natanon04/oneto3d-slicer-ha-api
```

### 2. สร้าง Cloudflare Tunnel ของเครื่องนี้

ใช้ tunnel ใหม่ ห้ามใช้ token เดียวกับ Ubuntu

1. เปิด Cloudflare Zero Trust > Networks > Tunnels > Create a tunnel > Cloudflared
2. ตั้งชื่อ `slicer-backup` แล้วคัดลอกเฉพาะ token (ข้อความยาวที่ขึ้นต้นด้วย `eyJ`)
3. เพิ่ม Public hostname: `slicer-backup.oneto3d.com` ชนิด `HTTP` ปลายทาง `localhost:8000`

### 3. ติดตั้งและตั้งค่า

1. หน้า add-on store เลือก **Oneto3D Slicer (backup)** > Install
   ครั้งแรกใช้เวลานาน เพราะเครื่องต้องดาวน์โหลด OrcaSlicer และสร้าง image เอง
2. แท็บ Configuration ใส่ค่าต่อไปนี้ แล้วกด Save และ Start

| ช่อง | ค่า |
|---|---|
| `api_key` | รหัสสุ่มใหม่ ยาวอย่างน้อย 32 ตัว |
| `callback_secret` | รหัสสุ่มใหม่อีกตัว ห้ามซ้ำกับ `api_key` |
| `tunnel_token` | token จากข้อ 2 |
| `website_host` | `app.oneto3d.com` |
| `max_job_memory_mb` | `6144` งานที่ใช้ RAM เกินนี้จะถูกหยุด |

สร้างรหัสสุ่มด้วยคำสั่งนี้ รันครั้งละหนึ่งรหัส และอย่าส่งรหัสในแชต

```bash
openssl rand -hex 32
```

3. เปิด **Watchdog** และ **Start on boot**

### 4. ตรวจว่าใช้ได้

เปิด `https://slicer-backup.oneto3d.com/health` ต้องเห็น `"status":"ok"`

### 5. บอกเว็บให้รู้จักเครื่องสำรอง

ใส่ใน environment ของทั้งแอปลูกค้าและแอดมินบน Plesk แล้วรีสตาร์ต

```
SLICER_BACKUP_BASE_URL=https://slicer-backup.oneto3d.com
SLICER_BACKUP_BEARER_TOKEN=<api_key>
SLICER_BACKUP_CALLBACK_SECRET=<callback_secret>
```

หน้า "ตรวจสอบระบบ" ในแอดมินจะแสดงบริการสไลซ์สำรอง

## อัปเดต

ทุกครั้งที่อัปเดต slicer บน Ubuntu ให้รันคำสั่งนี้บน Mac ใน repo `oneto3d-slicer-api` แล้วกด Update ที่ add-on ใน Home Assistant (ถ้ายังไม่เห็น ให้กด Check for updates ก่อน)

```bash
scripts/publish_haos_addon.sh --push
```

ถ้าสองเครื่องใช้โค้ดคนละรุ่น ราคาอาจไม่เท่ากัน แอดมินจะเตือนในหน้า "ตรวจสอบระบบ"

## เลิกใช้

ลบ `SLICER_BACKUP_BASE_URL` ออกจาก Plesk แล้วรีสตาร์ต เว็บจะกลับไปใช้ Ubuntu เครื่องเดียว

## แก้ปัญหา

| อาการ | สาเหตุ |
|---|---|
| add-on หยุดทันทีหลัง Start | `api_key` หรือ `callback_secret` สั้นเกินไปหรือซ้ำกัน ดูแท็บ Log |
| `/health` เปิดไม่ได้จากข้างนอก | `tunnel_token` ผิด หรือ Public hostname ไม่ได้ชี้ไป `localhost:8000` |
| แอดมินขึ้น "ติดต่อไม่ได้" แต่ `/health` เปิดได้ | `SLICER_BACKUP_BEARER_TOKEN` ไม่ตรงกับ `api_key` |
| ราคาไม่ขึ้นทั้งที่งานเสร็จ | `SLICER_BACKUP_CALLBACK_SECRET` ไม่ตรงกับ `callback_secret` |

ข้อมูลของ add-on ไม่ถูกเก็บใน Backup ของ Home Assistant เพราะสร้างใหม่ได้จากค่าที่ตั้งไว้
