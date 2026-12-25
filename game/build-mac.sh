#!/bin/sh
# Builds game/EMBERFALL.app (needs Node and the Xcode command line tools)
set -e
cd "$(dirname "$0")"
[ -d node_modules ] || npm ci
npm run build --silent
A=EMBERFALL.app/Contents; rm -rf EMBERFALL.app; mkdir -p $A/MacOS $A/Resources
cp -R dist $A/Resources/game
cat > $A/Info.plist <<P
<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>CFBundleName</key><string>EMBERFALL</string><key>CFBundleIdentifier</key><string>dev.emberfall.game</string><key>CFBundleExecutable</key><string>EMBERFALL</string><key>CFBundlePackageType</key><string>APPL</string><key>CFBundleShortVersionString</key><string>1.0.0</string><key>NSHighResolutionCapable</key><true/><key>LSMinimumSystemVersion</key><string>14.0</string></dict></plist>
P
swiftc -O -o $A/MacOS/EMBERFALL mac/main.swift
codesign --force -s - EMBERFALL.app
