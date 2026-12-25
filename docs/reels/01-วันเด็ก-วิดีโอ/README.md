# ไฟล์ต้นทางคลิปวันเด็ก/ปีใหม่ v1

วิดีโอ เสียงพูด และเพลงไม่ได้เก็บใน GitHub

ก่อนรัน วางไฟล์เหล่านี้ในโฟลเดอร์นี้:
- `Prompt-*.ttf` และ `logo-ekkasan.png` จาก `app/static/`
- `gsap.min.js` (npm gsap 3.15.0)
- `a/childrens-day-take1.mp3` (ElevenLabs เสียง PapaAndy เทค 1)
- `a/music.mp3` (corporate-upbeat) และ `a/{pop,tick,ding,whoosh,thud}.mp3` จากโฟลเดอร์คลิปเงินบริจาคใน Google Drive

ขั้นตอน:
1. `python build.py` (ต้องมี numpy, ffmpeg) ได้ `index.html` และ `audio.m4a`
2. `mkdir f && node render.js "$PWD" 0 1732` (ต้องมี playwright) ได้ภาพทีละเฟรม
3. `ffmpeg -framerate 30 -i f/%05d.jpg -i audio.m4a -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a copy -t 57.73 out.mp4`

`grid.png` และ `docs.png` คือหน้าจอระบบจริงที่ใช้ข้อมูลสมมติ
