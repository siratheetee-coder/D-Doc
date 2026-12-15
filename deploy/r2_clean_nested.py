"""ลบไฟล์สำรองเก่าที่ค้างในโฟลเดอร์ซ้อน ddoc-backups/ddoc-backups/ บน R2
(เกิดจาก BACKUP_S3_ENDPOINT เคยมี /ddoc-backups ต่อท้าย ก่อน 20 ต.ค. 2569 ไม่มีอะไรลบให้)
ไม่แตะไฟล์สำรองปัจจุบันใน ddoc-backups/ ชั้นแรก และ latest.zip

  sudo -u ddoc bash -c 'set -a; . /etc/ddoc.env; /opt/ddoc/.venv/bin/python /opt/ddoc/deploy/r2_clean_nested.py'          # ดูก่อน
  sudo -u ddoc bash -c 'set -a; . /etc/ddoc.env; /opt/ddoc/.venv/bin/python /opt/ddoc/deploy/r2_clean_nested.py --delete' # ลบจริง
"""
import os
import sys

import boto3

PREFIX = "ddoc-backups/ddoc-backups/"
c = boto3.client("s3", endpoint_url=os.environ.get("BACKUP_S3_ENDPOINT") or None,
                 aws_access_key_id=os.environ.get("BACKUP_S3_KEY_ID"),
                 aws_secret_access_key=os.environ.get("BACKUP_S3_SECRET"),
                 region_name=os.environ.get("BACKUP_S3_REGION", "auto"))
bucket = os.environ["BACKUP_S3_BUCKET"]
keys, size = [], 0
for page in c.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX):
    for o in page.get("Contents", []):
        keys.append(o["Key"]); size += o["Size"]
print(f"โฟลเดอร์ซ้อน {PREFIX}: {len(keys)} ไฟล์ {size / 1e9:.2f} GB")
if keys:
    print("เก่าสุด", min(keys).rsplit("/", 1)[-1], "ใหม่สุด", max(keys).rsplit("/", 1)[-1])
if "--delete" not in sys.argv:
    print("ยังไม่ลบ ถ้าถูกต้องให้รันซ้ำพร้อม --delete")
    sys.exit(0)
for i in range(0, len(keys), 1000):
    c.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": k} for k in keys[i:i + 1000]], "Quiet": True})
print("ลบแล้ว", len(keys), "ไฟล์")
