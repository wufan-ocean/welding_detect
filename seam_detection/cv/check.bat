@echo off
echo LOG_SIZE=
powershell -NoProfile -Command "(Get-Item 'c:\焊缝\seam_detection\cv\diagnose_output\console.log').Length"
echo PROC=
powershell -NoProfile -Command "(Get-Process python -ErrorAction SilentlyContinue | Measure-Object).Count"
