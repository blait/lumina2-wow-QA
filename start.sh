#!/bin/sh
# 게임 QA 플랫폼 실행. 필요: macOS 14+, Xcode 명령줄 도구, uv, Bedrock 접근 권한이 있는 AWS 자격 증명 (시험용 게임 빌드에는 Node 20+)
set -e
cd "$(dirname "$0")"
[ platform/bridge/wincap -nt platform/bridge/main.swift ] || swiftc -O -o platform/bridge/wincap platform/bridge/main.swift
[ -d game/EMBERFALL.app ] || game/build-mac.sh
cd platform && exec uv run --quiet python -m emberqa.server
