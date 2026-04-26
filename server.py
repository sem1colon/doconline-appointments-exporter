#!/usr/bin/env python3
"""
Local web UI for fetching DocOnline fulfilled appointments.

Usage:
  python3 server.py          # opens http://localhost:8765 in your browser

No third-party packages required.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict
from urllib import parse

# Import core logic from fetch_appointments
from fetch_appointments import (
    login,
    fetch_fulfilled_in_range,
    write_csv,
)
import datetime

PORT = 8765

# Active jobs: job_id -> {"queue": Queue, "csv_path": str|None, "done": bool}
_jobs: Dict[str, Any] = {}
_jobs_lock = threading.Lock()

# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>DocOnline Fulfilled Appointments Exporter</title>
<style>
  :root {
    --leaf-950: #0e3125;
    --leaf-900: #174334;
    --leaf-800: #1f5a45;
    --leaf-700: #2d7157;
    --leaf-600: #4d8b6e;
    --leaf-500: #7ea58d;
    --mint-100: #edf4ef;
    --mint-050: #f8faf6;
    --sun-500: #c8a439;
    --sun-300: #e0cb8b;
    --sun-200: #f5edd0;
    --card: rgba(251, 248, 240, 0.93);
    --ink: #21382d;
    --muted: #6d7b73;
    --border: rgba(31, 90, 69, 0.12);
    --shadow: 0 30px 80px rgba(21, 57, 42, 0.12);
  }
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "Avenir Next", "Segoe UI", sans-serif;
    color: var(--ink);
    min-height: 100vh;
    overflow-x: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
    background: linear-gradient(90deg, #005d82 0%, #096577 8%, #6dbf00 93%, #6dbf00 100%);
    padding: 28px;
  }
  body::before {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    z-index: 0;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='320' height='320' viewBox='0 0 320 320'%3E%3C!-- Stethoscope top-left --%3E%3Ccircle cx='38' cy='44' r='10' stroke='rgba(0,93,130,0.13)' stroke-width='3' fill='none'/%3E%3Cpath d='M28 44 Q20 44 20 52 Q20 64 32 64 Q44 64 44 52' stroke='rgba(0,93,130,0.11)' stroke-width='3' fill='none' stroke-linecap='round'/%3E%3Ccircle cx='44' cy='52' r='4' fill='rgba(0,93,130,0.10)'/%3E%3C!-- Medical cross top-right --%3E%3Crect x='258' y='20' width='5' height='20' rx='2.5' fill='rgba(109,191,0,0.13)'/%3E%3Crect x='251' y='27' width='20' height='5' rx='2.5' fill='rgba(109,191,0,0.13)'/%3E%3C!-- Heart / counselling center-top --%3E%3Cpath d='M155 55 C155 49 148 44 142 49 C136 44 129 49 129 55 C129 63 142 72 142 72 C142 72 155 63 155 55Z' fill='rgba(200,80,80,0.08)'/%3E%3C!-- Chat bubble (counselling) left-mid --%3E%3Crect x='14' y='140' width='42' height='28' rx='10' fill='rgba(0,93,130,0.08)'/%3E%3Cpath d='M24 168 L18 178 L34 168' fill='rgba(0,93,130,0.08)'/%3E%3Ccircle cx='25' cy='154' r='2.5' fill='rgba(0,93,130,0.12)'/%3E%3Ccircle cx='35' cy='154' r='2.5' fill='rgba(0,93,130,0.12)'/%3E%3C!-- Apple top-center-right --%3E%3Ccircle cx='230' cy='88' r='13' fill='rgba(109,191,0,0.08)'/%3E%3Cpath d='M230 75 Q233 68 238 66' stroke='rgba(109,191,0,0.12)' stroke-width='2' stroke-linecap='round' fill='none'/%3E%3Cpath d='M224 81 Q220 74 225 70' stroke='rgba(109,191,0,0.09)' stroke-width='1.8' stroke-linecap='round' fill='none'/%3E%3C!-- Fork + knife (diet) bottom-left --%3E%3Cline x1='55' y1='230' x2='55' y2='265' stroke='rgba(0,93,130,0.10)' stroke-width='2.5' stroke-linecap='round'/%3E%3Cpath d='M50 230 L50 245 Q50 248 55 248 Q60 248 60 245 L60 230' stroke='rgba(0,93,130,0.10)' stroke-width='2' fill='none' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cline x1='72' y1='230' x2='72' y2='265' stroke='rgba(0,93,130,0.10)' stroke-width='2.5' stroke-linecap='round'/%3E%3Cpath d='M68 230 Q68 242 72 244' stroke='rgba(0,93,130,0.08)' stroke-width='2' fill='none' stroke-linecap='round'/%3E%3C!-- Pill / capsule right-mid --%3E%3Cellipse cx='275' cy='168' rx='8' ry='18' rx='8' fill='none' stroke='rgba(0,93,130,0.11)' stroke-width='2.5' transform='rotate(30 275 168)'/%3E%3Cline x1='266' y1='161' x2='284' y2='175' stroke='rgba(0,93,130,0.09)' stroke-width='2' stroke-linecap='round'/%3E%3C!-- Clipboard / chart bottom-right --%3E%3Crect x='248' y='248' width='42' height='48' rx='8' fill='none' stroke='rgba(109,191,0,0.12)' stroke-width='2.5'/%3E%3Crect x='260' y='243' width='18' height='8' rx='4' fill='rgba(109,191,0,0.10)'/%3E%3Cline x1='258' y1='266' x2='282' y2='266' stroke='rgba(109,191,0,0.11)' stroke-width='2' stroke-linecap='round'/%3E%3Cline x1='258' y1='275' x2='276' y2='275' stroke='rgba(109,191,0,0.08)' stroke-width='2' stroke-linecap='round'/%3E%3Cline x1='258' y1='284' x2='270' y2='284' stroke='rgba(109,191,0,0.06)' stroke-width='2' stroke-linecap='round'/%3E%3C!-- Leaf bottom-center --%3E%3Cpath d='M155 278 C160 262 174 264 172 279 C170 291 154 290 155 278Z' fill='rgba(109,191,0,0.09)'/%3E%3C!-- Dot accents --%3E%3Ccircle cx='110' cy='110' r='2.5' fill='rgba(0,93,130,0.08)'/%3E%3Ccircle cx='200' cy='130' r='2' fill='rgba(109,191,0,0.09)'/%3E%3Ccircle cx='140' cy='200' r='2' fill='rgba(0,93,130,0.07)'/%3E%3Ccircle cx='210' cy='210' r='3' fill='rgba(200,80,80,0.07)'/%3E%3Ccircle cx='100' cy='290' r='2' fill='rgba(109,191,0,0.07)'/%3E%3C/svg%3E");
    background-repeat: repeat;
    background-size: 320px 320px;
  }
  body::after {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    z-index: 0;
    background:
      radial-gradient(ellipse at 8% 12%, rgba(0,93,130,0.18) 0%, transparent 38%),
      radial-gradient(ellipse at 92% 88%, rgba(109,191,0,0.14) 0%, transparent 40%);
  }
  .shell {
    width: min(1180px, 100%);
    margin: 0 auto;
    display: grid;
    grid-template-columns: 1.02fr 0.98fr;
    gap: 24px;
    align-items: stretch;
  }
  body.is-loading .shell {
    min-height: calc(100vh - 56px);
    max-width: 780px;
    grid-template-columns: 1fr;
    align-items: center;
  }
  .hero, .card {
    border: 1px solid var(--border);
    border-radius: 28px;
    box-shadow: var(--shadow);
    backdrop-filter: blur(18px);
    position: relative;
    overflow: hidden;
  }
  .hero {
    background:
      radial-gradient(circle at 86% 18%, rgba(200, 164, 57, 0.1), transparent 20%),
      linear-gradient(180deg, rgba(255, 255, 255, 0.99), rgba(249, 247, 240, 0.98));
    color: var(--leaf-900);
    padding: 34px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .hero::before, .hero::after {
    content: "";
    position: absolute;
    border-radius: 999px;
    pointer-events: none;
  }
  .hero::before {
    width: 260px;
    height: 260px;
    right: -70px;
    top: -70px;
    background: radial-gradient(circle, rgba(31, 90, 69, 0.08), transparent 70%);
  }
  .hero::after {
    width: 340px;
    height: 340px;
    left: -110px;
    bottom: -110px;
    background: radial-gradient(circle, rgba(200, 164, 57, 0.14), transparent 72%);
  }
  .badge-icon,
  .field-icon,
  .step-icon,
  .stat-icon,
  .download-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
  }
  .badge-icon svg,
  .field-icon svg,
  .step-icon svg,
  .stat-icon svg,
  .download-icon svg {
    width: 100%;
    height: 100%;
    display: block;
  }
  .hero h1 {
    font-size: clamp(2.4rem, 4vw, 4.1rem);
    line-height: 0.98;
    letter-spacing: -0.04em;
    max-width: 8ch;
    color: var(--leaf-900);
    animation: riseUp 900ms ease-out both;
  }
  .hero-kicker {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 8px 12px;
    border-radius: 999px;
    width: fit-content;
    background: rgba(31, 90, 69, 0.06);
    border: 1px solid rgba(31, 90, 69, 0.08);
    color: var(--leaf-800);
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.01em;
    animation: driftIn 800ms ease-out both;
  }
  .hero p {
    margin-top: 14px;
    max-width: 38ch;
    color: var(--muted);
    font-size: 0.95rem;
    line-height: 1.65;
    animation: riseUp 1100ms ease-out both;
  }
  .hero-points {
    margin-top: 22px;
    display: grid;
    gap: 10px;
    max-width: 40ch;
  }
  .hero-point {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    padding: 12px 14px;
    border-radius: 18px;
    background: rgba(255, 255, 255, 0.58);
    border: 1px solid rgba(31, 90, 69, 0.08);
    animation: riseUp 1200ms ease-out both;
  }
  .hero-point-icon {
    flex: 0 0 auto;
    width: 34px;
    height: 34px;
    border-radius: 12px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: linear-gradient(145deg, rgba(31, 90, 69, 0.1), rgba(200, 164, 57, 0.16));
    color: var(--leaf-800);
  }
  .hero-point-icon svg {
    width: 18px;
    height: 18px;
  }
  .hero-point strong {
    display: block;
    font-size: 0.92rem;
    color: var(--leaf-900);
    margin-bottom: 3px;
  }
  .hero-point span {
    display: block;
    color: var(--muted);
    line-height: 1.55;
    font-size: 0.84rem;
  }
  .hero-art {
    margin-top: 22px;
    position: relative;
    min-height: 220px;
    border-radius: 20px;
    overflow: hidden;
    border: 1px solid rgba(31, 90, 69, 0.10);
  }
  .hero-art img {
    width: 100%;
    height: 220px;
    object-fit: cover;
    object-position: center;
    display: block;
    border-radius: 20px;
  }
  .hero-art::before {
    content: "";
    position: absolute;
    inset: auto auto -24px -30px;
    width: 220px;
    height: 220px;
    border-radius: 999px;
    background: radial-gradient(circle, rgba(255,255,255,0.12), transparent 72%);
  }
  .care-board {
    position: absolute;
    inset: 22px;
    display: grid;
    grid-template-columns: 1.05fr 0.95fr;
    gap: 18px;
    align-items: center;
  }
  .care-copy {
    padding: 10px 0;
  }
  .care-copy strong {
    display: block;
    color: var(--leaf-900);
    font-size: 1.28rem;
    margin-bottom: 8px;
  }
  .care-copy span {
    display: block;
    color: var(--muted);
    line-height: 1.6;
    font-size: 0.92rem;
  }
  .care-tags {
    margin-top: 16px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .care-tag {
    padding: 8px 12px;
    border-radius: 999px;
    background: rgba(31, 90, 69, 0.08);
    color: var(--leaf-800);
    font-size: 0.76rem;
    font-weight: 700;
  }
  .care-illustration {
    position: relative;
    min-height: 224px;
    border-radius: 24px;
    background: linear-gradient(180deg, rgba(255,255,255,0.94), rgba(245, 237, 208, 0.74));
    border: 1px solid rgba(31, 90, 69, 0.08);
    overflow: hidden;
  }
    .hero-footer {
      margin-top: 18px;
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
    }
    .hero-metric {
      padding: 14px 16px;
      border-radius: 18px;
      background: rgba(255,255,255,0.62);
      border: 1px solid rgba(31, 90, 69, 0.08);
    }
    .hero-metric strong {
      display: block;
      color: var(--leaf-900);
      font-size: 1rem;
      margin-bottom: 5px;
    }
    .hero-metric span {
      display: block;
      color: var(--muted);
      font-size: 0.8rem;
      line-height: 1.45;
    }
  .care-illustration svg {
    position: absolute;
    inset: 8px;
    width: calc(100% - 16px);
    height: calc(100% - 16px);
    display: block;
  }
  .card {
    background: linear-gradient(135deg, #005d82 0%, #096577 30%, #1a7a40 70%, #6dbf00 100%);
    padding: 30px;
    min-height: auto;
  }
  body.is-loading .hero,
  body.is-loading .header-row,
  body.is-loading form {
    display: none;
  }
  body.is-loading .card {
    min-height: auto;
    padding: 28px;
    max-width: 780px;
    width: 100%;
    margin: 0 auto;
  }
  .card::before {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(180deg, rgba(255,255,255,0.07), transparent 50%);
    pointer-events: none;
  }
  .header-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
  }
  .eyebrow {
    color: rgba(255,255,255,0.62);
    font-size: 0.80rem;
    font-weight: 600;
    letter-spacing: 0.01em;
    margin-bottom: 8px;
  }
  .card h2 {
    font-size: 1.6rem;
    line-height: 1.1;
    letter-spacing: -0.02em;
    white-space: nowrap;
    color: #fff;
  }
  .subtitle {
    margin-top: 8px;
    color: var(--muted);
    line-height: 1.6;
    max-width: 30ch;
  }
  .status-pill {
    padding: 10px 14px;
    border-radius: 999px;
    background: rgba(255,255,255,0.15);
    border: 1px solid rgba(255,255,255,0.25);
    color: #fff;
    font-size: 0.82rem;
    font-weight: 700;
    white-space: nowrap;
  }
  form {
    margin-top: 22px;
    display: grid;
    gap: 16px;
  }
  .section-title {
    font-size: 0.80rem;
    font-weight: 700;
    letter-spacing: 0.01em;
    color: rgba(255,255,255,0.70);
    margin-bottom: 2px;
  }
  .field-grid {
    display: grid;
    gap: 14px;
  }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .field {
    background: rgba(255,255,255,0.12);
    border: 1px solid rgba(255,255,255,0.20);
    border-radius: 18px;
    padding: 14px;
    transition: transform 180ms ease, border-color 180ms ease, box-shadow 180ms ease;
  }
  .field:focus-within {
    transform: translateY(-1px);
    border-color: rgba(255,255,255,0.45);
    box-shadow: 0 12px 24px rgba(0,0,0,0.15);
  }
  label {
    display: block;
    font-size: 0.8rem;
    font-weight: 700;
    color: rgba(255,255,255,0.80);
    margin-bottom: 6px;
  }
  .label-with-icon {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .field-icon {
    width: 18px;
    height: 18px;
    color: var(--leaf-700);
  }
  .hint {
    font-size: 0.78rem;
    color: var(--muted);
    margin-top: 4px;
  }
  input {
    width: 100%;
    border: 0;
    background: transparent;
    font-size: 0.98rem;
    color: #fff;
    outline: none;
    padding: 4px 0;
  }
  input::placeholder { color: rgba(255,255,255,0.38); }
  .action-bar {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-top: 6px;
  }
  button[type=submit] {
    flex: 1;
    border: 0;
    border-radius: 18px;
    padding: 17px 22px;
    background: linear-gradient(90deg, #f5c518 0%, #6dbf00 55%, #3aaa5c 100%);
    color: #0a2e1a;
    font-size: 1rem;
    font-weight: 900;
    letter-spacing: 0.02em;
    cursor: pointer;
    position: relative;
    overflow: hidden;
    transition: transform 180ms ease, box-shadow 180ms ease, filter 180ms ease;
    box-shadow: 0 6px 28px rgba(109,191,0,0.45), 0 2px 8px rgba(0,0,0,0.18);
  }
  button[type=submit]::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(180deg, rgba(255,255,255,0.18) 0%, transparent 60%);
    pointer-events: none;
    border-radius: inherit;
  }
  button[type=submit]:hover {
    transform: translateY(-2px);
    filter: brightness(1.06) saturate(1.08);
    box-shadow: 0 12px 36px rgba(109,191,0,0.55), 0 4px 12px rgba(0,0,0,0.2);
  }
  button[type=submit]:active {
    transform: translateY(0);
    filter: brightness(0.97);
  }
  button[type=submit]:disabled {
    cursor: not-allowed;
    opacity: 0.6;
    transform: none;
  }
  .mini-note {
    padding: 12px 14px;
    border-radius: 16px;
    background: rgba(243, 201, 72, 0.14);
    color: #6c5b11;
    font-size: 0.82rem;
    line-height: 1.5;
  }
  .mini-note strong {
    color: #5a4a11;
  }
  #error-msg {
    color: #b42318;
    background: #fff1f0;
    border: 1px solid #f0c5c1;
    font-size: 0.84rem;
    padding: 12px 14px;
    border-radius: 14px;
    display: none;
  }
  #progress-wrap {
    margin-top: 24px;
    display: none;
    animation: fadeCard 320ms ease-out both;
  }
  body.is-loading #progress-wrap {
    display: block;
    margin-top: 0;
  }
  .progress-panel {
    border-radius: 24px;
    padding: 24px;
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.98), rgba(248, 245, 236, 0.98));
    border: 1px solid rgba(31, 90, 69, 0.12);
  }
  body.is-loading .progress-panel {
    min-height: 420px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    box-shadow: 0 28px 80px rgba(29, 62, 43, 0.14);
  }
  .progress-top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 14px;
  }
  .progress-top h3 {
    font-size: 1.1rem;
    color: var(--leaf-900);
  }
  body.is-loading .progress-top h3 {
    font-size: 1.8rem;
    line-height: 1.1;
    letter-spacing: -0.03em;
    max-width: 14ch;
    color: var(--leaf-900);
    animation: riseUp 800ms 300ms ease-out both;
  }
  .progress-top-copy {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .progress-kicker {
    text-transform: uppercase;
    letter-spacing: 0.08em;
    font-size: 0.76rem;
    font-weight: 800;
    color: var(--leaf-700);
    animation: riseUp 800ms 200ms ease-out both;
  }
  .progress-percent {
    color: var(--leaf-800);
    font-weight: 800;
    font-size: 1.05rem;
  }
  body.is-loading .progress-percent {
    font-size: 1.5rem;
    animation: riseUp 800ms 300ms ease-out both;
  }
  .progress-track {
    height: 14px;
    margin-top: 14px;
    background: rgba(40, 111, 64, 0.1);
    border-radius: 999px;
    overflow: hidden;
    position: relative;
    animation: riseUp 800ms 400ms ease-out both;
  }
  .progress-fill {
    height: 100%;
    width: 0%;
    border-radius: inherit;
    background: linear-gradient(90deg, #2c7055, #6b9a73, #c8a439);
    box-shadow: 0 4px 18px rgba(110, 179, 71, 0.34);
    transition: width 420ms ease;
    position: relative;
  }
  .progress-fill::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(110deg, transparent 0%, rgba(255,255,255,0.5) 48%, transparent 100%);
    animation: shimmer 1.6s linear infinite;
  }
  .progress-caption {
    margin-top: 10px;
    color: var(--muted);
    font-size: 0.84rem;
    animation: riseUp 800ms 500ms ease-out both;
  }
  body.is-loading .progress-caption {
    font-size: 0.95rem;
    margin-top: 12px;
  }
  .loading-cards {
    margin-top: 18px;
    display: grid;
    grid-template-columns: 1fr;
    gap: 14px;
    animation: riseUp 800ms 600ms ease-out both;
  }
  body.is-loading .loading-cards {
    grid-template-columns: 1fr;
    margin-top: 18px;
  }
  .trivia-card::before {
    content: "";
    position: absolute;
    right: -18px;
    top: -18px;
    width: 90px;
    height: 90px;
    border-radius: 999px;
    background: radial-gradient(circle, rgba(215, 177, 59, 0.18), transparent 70%);
  }
  .trivia-card {
    border-radius: 20px;
    padding: 18px;
    min-height: 138px;
    position: relative;
    overflow: hidden;
  }
  .trivia-card {
    background: linear-gradient(145deg, rgba(255,255,255,0.98), rgba(244, 250, 246, 0.92));
    border: 1px solid rgba(31, 90, 69, 0.14);
    box-shadow: 0 16px 36px rgba(23, 67, 52, 0.08);
  }
  .trivia-card::after {
    content: "";
    position: absolute;
    left: 0;
    top: 18px;
    bottom: 18px;
    width: 4px;
    border-radius: 999px;
    background: linear-gradient(180deg, #c8a439 0%, #6dbf00 100%);
  }
  body.is-loading .trivia-card {
    min-height: 0;
  }
  .trivia-label {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    font-size: 0.72rem;
    font-weight: 900;
    padding: 7px 11px;
    border-radius: 999px;
    background: rgba(200, 164, 57, 0.12);
    border: 1px solid rgba(200, 164, 57, 0.2);
  }
  .trivia-label { color: #8c6b00; }
  .trivia-body {
    margin-top: 12px;
    color: #536657;
    font-size: 0.88rem;
    line-height: 1.55;
    min-height: 0;
    max-width: 52ch;
  }
  .trivia-splash {
    margin-top: 16px;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }
  .trivia-pill {
    padding: 13px 13px 12px;
    border-radius: 16px;
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.96), rgba(245, 249, 246, 0.88));
    border: 1px solid rgba(31, 90, 69, 0.1);
    min-height: 96px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.9);
    transform: translateY(0);
    transition: transform 220ms ease, opacity 220ms ease;
  }
  .trivia-pill.flash {
    animation: triviaFlash 420ms ease;
  }
  .trivia-pill-label {
    font-size: 0.68rem;
    font-weight: 800;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #7c8e84;
  }
  .trivia-pill-body {
    margin-top: 7px;
    font-size: 0.84rem;
    line-height: 1.5;
    color: #31463b;
    font-weight: 600;
  }
  .details-row {
    margin-top: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    animation: riseUp 800ms 700ms ease-out both;
  }
  .details-toggle {
    border: 0;
    background: transparent;
    color: var(--leaf-800);
    font-size: 0.84rem;
    font-weight: 700;
    cursor: pointer;
    padding: 4px 0;
  }
  .details-toggle:hover {
    color: var(--leaf-900);
  }
  .spinner {
    width: 34px;
    height: 34px;
    border-radius: 999px;
    border: 4px solid rgba(31, 90, 69, 0.12);
    border-top-color: var(--sun-500);
    border-right-color: var(--leaf-700);
    animation: spin 1s linear infinite, riseUp 800ms 200ms ease-out both;
  }
  #log {
    margin-top: 14px;
    background: #173f31;
    color: #eef8f0;
    border-radius: 20px;
    padding: 16px;
    font-family: "SF Mono", Menlo, monospace;
    font-size: 0.78rem;
    line-height: 1.7;
    height: 200px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-word;
    border: 1px solid rgba(114, 195, 112, 0.14);
    display: none;
    animation: riseUp 800ms 800ms ease-out both;
  }
  #log.show {
    display: block;
  }
  body.is-loading #log {
    height: 160px;
    margin-top: 18px;
  }
  .log-info  { color: #d5fdd0; }
  .log-warn  { color: #f6e2a1; }
  .log-error { color: #ffb2a8; }
  .log-done  { color: #aaf0b5; font-weight: 700; }
  #download-wrap {
    margin-top: 18px;
    display: none;
    text-align: center;
    animation: riseUp 800ms 900ms ease-out both;
  }
  body.is-loading #download-wrap {
    margin-top: 0;
    position: static;
    text-align: right;
  }
  #download-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 14px 26px;
    background: linear-gradient(135deg, #174334, #2d7157 70%, #c8a439 135%);
    color: #fffef6;
    border-radius: 999px;
    font-size: 0.92rem;
    font-weight: 800;
    text-decoration: none;
    box-shadow: 0 18px 30px rgba(57, 119, 55, 0.24);
    transition: transform 180ms ease;
  }
  #download-btn:hover { transform: translateY(-1px); }
  #download-btn.ready {
    display: inline-flex;
  }
  #download-btn.is-busy {
    opacity: 0.78;
    pointer-events: none;
  }
  @keyframes shimmer {
    from { transform: translateX(-100%); }
    to { transform: translateX(180%); }
  }
  @keyframes pulseWave {
    0% { transform: scale(0.6); opacity: 0.9; }
    100% { transform: scale(1.55); opacity: 0; }
  }
  @keyframes spin {
    to { transform: rotate(360deg); }
  }
  @keyframes riseUp {
    from { opacity: 0; transform: translateY(18px); }
    to { opacity: 1; transform: translateY(0); }
  }
  @keyframes driftIn {
    from { opacity: 0; transform: translateX(-10px); }
    to { opacity: 1; transform: translateX(0); }
  }
  @keyframes fadeCard {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
  }
  @keyframes triviaFlash {
    0% { opacity: 0.55; transform: translateY(6px); }
    100% { opacity: 1; transform: translateY(0); }
  }
  @media (max-width: 960px) {
    .shell { grid-template-columns: 1fr; }
    .hero, .card { min-height: auto; }
  }
  @media (max-width: 640px) {
    body { padding: 16px; }
    .hero, .card { padding: 22px; border-radius: 24px; }
    .row, .loading-cards, .care-board, .hero-footer, .trivia-splash { grid-template-columns: 1fr; }
    .header-row { flex-direction: column; }
    .card h2 { max-width: none; }
    body.is-loading #download-wrap { text-align: center; }
    #download-btn { width: 100%; }
  }

  /* ── Splash screen ── */
  #splash {
    position: fixed;
    inset: 0;
    z-index: 9999;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    background: linear-gradient(90deg, #005d82 0%, #096577 8%, #6dbf00 93%, #6dbf00 100%);
    gap: 22px;
    transition: opacity 0.55s ease, transform 0.55s ease;
  }
  #splash.hide {
    opacity: 0;
    pointer-events: none;
  }
  .splash-logo {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    animation: splashIn 0.7s cubic-bezier(0.22,1,0.36,1) both;
  }
  .splash-icon {
    width: 72px;
    height: 72px;
    border-radius: 22px;
    background: rgba(255,255,255,0.10);
    border: 1.5px solid rgba(255,255,255,0.18);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .splash-wordmark {
    font-size: 1.45rem;
    font-weight: 700;
    color: #fff;
    letter-spacing: -0.01em;
  }
  .splash-wordmark span {
    color: #c8a439;
  }
  .splash-tagline {
    font-size: 0.82rem;
    color: rgba(255,255,255,0.52);
    letter-spacing: 0.12em;
    text-transform: uppercase;
    animation: splashIn 0.7s 0.15s cubic-bezier(0.22,1,0.36,1) both;
  }
  .splash-bar-wrap {
    width: 140px;
    height: 3px;
    border-radius: 99px;
    background: rgba(255,255,255,0.12);
    overflow: hidden;
    animation: splashIn 0.6s 0.2s ease both;
  }
  .splash-bar {
    height: 100%;
    width: 0%;
    background: linear-gradient(90deg, #c8a439, #f0d98a);
    border-radius: 99px;
    animation: splashProgress 1.1s 0.3s cubic-bezier(0.4,0,0.2,1) forwards;
  }
  @keyframes splashIn {
    from { opacity: 0; transform: translateY(12px); }
    to   { opacity: 1; transform: translateY(0); }
  }
  @keyframes splashProgress {
    from { width: 0%; }
    to   { width: 100%; }
  }
  body.splash-active .shell {
    opacity: 0;
  }
  .shell {
    transition: opacity 0.45s ease;
  }
</style>
</head>
<body class="splash-active">

<div id="splash">
  <div class="splash-logo">
    <div class="splash-icon">
      <svg width="38" height="38" viewBox="0 0 38 38" fill="none" xmlns="http://www.w3.org/2000/svg">
        <circle cx="19" cy="19" r="13" stroke="#c8a439" stroke-width="2.2"/>
        <path d="M19 13v6l4 2" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
        <path d="M10 8c3-4 9-5 13-2" stroke="rgba(255,255,255,0.35)" stroke-width="1.5" stroke-linecap="round"/>
        <path d="M28 8c-2-3-7-4-10-2" stroke="rgba(200,164,57,0.45)" stroke-width="1.5" stroke-linecap="round"/>
      </svg>
    </div>
    <div class="splash-wordmark">Doc<span>Online</span></div>
  </div>
  <div class="splash-tagline">Analytics &amp; Reporting</div>
  <div class="splash-bar-wrap">
    <div class="splash-bar"></div>
  </div>
</div>

<div class="shell">
  <section class="hero">
    <div>
      <div class="hero-kicker">DocOnline Utility</div>
      <h1>Fulfilled appointments, simplified.</h1>
      <p>For Dieticians and Doctors at DocOnline — pull a clean fulfilled appointments report for any date range in seconds.</p>
      <div class="care-tags" style="margin-top:20px;">
        <div class="care-tag">Dietician</div>
        <div class="care-tag">Doctor</div>
        <div class="care-tag">Analytics &amp; Review</div>
      </div>
      <div class="hero-art">
        <svg viewBox="0 0 520 210" fill="none" xmlns="http://www.w3.org/2000/svg" style="width:100%;height:210px;display:block;border-radius:20px;" aria-label="DocOnline fulfilled appointments analytics dashboard">
          <defs>
            <linearGradient id="hBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#eaf5f0"/><stop offset="100%" stop-color="#dceefa"/></linearGradient>
            <linearGradient id="bG" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#3aaa5c"/><stop offset="100%" stop-color="#6dbf00"/></linearGradient>
            <linearGradient id="bB" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#005d82"/><stop offset="100%" stop-color="#1a9fc0"/></linearGradient>
            <filter id="cs" x="-6%" y="-6%" width="112%" height="128%"><feDropShadow dx="0" dy="2" stdDeviation="4" flood-color="rgba(0,60,40,0.09)"/></filter>
          </defs>

          <!-- bg -->
          <rect width="520" height="210" rx="20" fill="url(#hBg)"/>
          <!-- subtle dot pattern -->
          <pattern id="dp" x="0" y="0" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="rgba(0,93,130,0.06)"/></pattern>
          <rect width="520" height="210" rx="20" fill="url(#dp)"/>

          <!-- ╔══════════════╗
               KPI CARDS (left)
               ╚══════════════╝ -->
          <!-- card: Fulfilled -->
          <rect x="16" y="14" width="114" height="54" rx="12" fill="#fff" filter="url(#cs)"/>
          <rect x="16" y="14" width="114" height="6" rx="12" fill="#6dbf00" opacity="0.25"/>
          <text x="28" y="34" font-size="8.5" font-weight="700" letter-spacing="0.07em" fill="#4a8a6a" font-family="Avenir Next,Segoe UI,sans-serif">FULFILLED</text>
          <text x="28" y="54" font-size="20" font-weight="800" fill="#174334" font-family="Avenir Next,Segoe UI,sans-serif">98%</text>
          <rect x="92" y="29" width="30" height="14" rx="7" fill="#edfbf0"/>
          <text x="107" y="40" text-anchor="middle" font-size="8" font-weight="700" fill="#3aaa5c" font-family="Avenir Next,Segoe UI,sans-serif">▲ 4%</text>

          <!-- card: Total -->
          <rect x="16" y="78" width="114" height="54" rx="12" fill="#fff" filter="url(#cs)"/>
          <rect x="16" y="78" width="114" height="6" rx="12" fill="#005d82" opacity="0.18"/>
          <text x="28" y="98" font-size="8.5" font-weight="700" letter-spacing="0.07em" fill="#3a6a9a" font-family="Avenir Next,Segoe UI,sans-serif">APPOINTMENTS</text>
          <text x="28" y="118" font-size="20" font-weight="800" fill="#174334" font-family="Avenir Next,Segoe UI,sans-serif">1,284</text>

          <!-- card: Rating -->
          <rect x="16" y="143" width="114" height="50" rx="12" fill="#fff" filter="url(#cs)"/>
          <rect x="16" y="143" width="114" height="6" rx="12" fill="#c8a439" opacity="0.22"/>
          <text x="28" y="162" font-size="8.5" font-weight="700" letter-spacing="0.07em" fill="#8c6b00" font-family="Avenir Next,Segoe UI,sans-serif">AVG RATING</text>
          <text x="28" y="182" font-size="18" font-weight="800" fill="#174334" font-family="Avenir Next,Segoe UI,sans-serif">4.8 ★</text>

          <!-- ╔══════════════════╗
               BAR CHART (centre)
               ╚══════════════════╝ -->
          <rect x="146" y="14" width="216" height="182" rx="14" fill="#fff" filter="url(#cs)"/>
          <!-- header -->
          <text x="158" y="33" font-size="9" font-weight="700" letter-spacing="0.06em" fill="#3a6a9a" font-family="Avenir Next,Segoe UI,sans-serif">MONTHLY FULFILLED</text>
          <!-- y-axis guide lines -->
          <line x1="158" y1="56" x2="352" y2="56" stroke="#e8f0ec" stroke-width="1"/>
          <line x1="158" y1="90" x2="352" y2="90" stroke="#e8f0ec" stroke-width="1"/>
          <line x1="158" y1="124" x2="352" y2="124" stroke="#e8f0ec" stroke-width="1"/>
          <!-- x-axis -->
          <line x1="158" y1="158" x2="352" y2="158" stroke="#d0e4d8" stroke-width="1"/>
          <!-- bars -->
          <rect x="164" y="110" width="20" height="48" rx="4" fill="url(#bB)" opacity="0.7"/>
          <rect x="191" y="88"  width="20" height="70" rx="4" fill="url(#bG)"/>
          <rect x="218" y="98"  width="20" height="60" rx="4" fill="url(#bB)" opacity="0.7"/>
          <rect x="245" y="72"  width="20" height="86" rx="4" fill="url(#bG)"/>
          <rect x="272" y="92"  width="20" height="66" rx="4" fill="url(#bB)" opacity="0.7"/>
          <rect x="299" y="60"  width="20" height="98" rx="4" fill="url(#bG)"/>
          <rect x="326" y="80"  width="20" height="78" rx="4" fill="url(#bB)" opacity="0.85"/>
          <!-- month labels -->
          <text x="174" y="170" text-anchor="middle" font-size="7.5" fill="#8aaa99" font-family="Avenir Next,Segoe UI,sans-serif">Oct</text>
          <text x="201" y="170" text-anchor="middle" font-size="7.5" fill="#8aaa99" font-family="Avenir Next,Segoe UI,sans-serif">Nov</text>
          <text x="228" y="170" text-anchor="middle" font-size="7.5" fill="#8aaa99" font-family="Avenir Next,Segoe UI,sans-serif">Dec</text>
          <text x="255" y="170" text-anchor="middle" font-size="7.5" fill="#8aaa99" font-family="Avenir Next,Segoe UI,sans-serif">Jan</text>
          <text x="282" y="170" text-anchor="middle" font-size="7.5" fill="#8aaa99" font-family="Avenir Next,Segoe UI,sans-serif">Feb</text>
          <text x="309" y="170" text-anchor="middle" font-size="7.5" fill="#8aaa99" font-family="Avenir Next,Segoe UI,sans-serif">Mar</text>
          <text x="336" y="170" text-anchor="middle" font-size="7.5" font-weight="700" fill="#c8a439" font-family="Avenir Next,Segoe UI,sans-serif">Apr</text>
          <!-- trend line -->
          <polyline points="174,114 201,92 228,102 255,76 282,96 309,64 336,84" stroke="#f5c518" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
          <circle cx="309" cy="64" r="4" fill="#f5c518"/>
          <circle cx="336" cy="84" r="3.5" fill="#fff" stroke="#f5c518" stroke-width="2"/>
          <!-- tooltip on peak -->
          <rect x="295" y="46" width="28" height="14" rx="5" fill="#174334"/>
          <text x="309" y="57" text-anchor="middle" font-size="8" font-weight="700" fill="#fff" font-family="Avenir Next,Segoe UI,sans-serif">+12%</text>

          <!-- ╔══════════════╗
               DONUT (right)
               ╚══════════════╝ -->
          <rect x="378" y="14" width="128" height="182" rx="14" fill="#fff" filter="url(#cs)"/>
          <text x="392" y="33" font-size="9" font-weight="700" letter-spacing="0.06em" fill="#3a6a9a" font-family="Avenir Next,Segoe UI,sans-serif">BY SPECIALTY</text>
          <!-- donut -->
          <circle cx="442" cy="100" r="38" stroke="#f0f5f2" stroke-width="14" fill="none"/>
          <circle cx="442" cy="100" r="38" stroke="url(#bG)"  stroke-width="14" fill="none" stroke-dasharray="86 153" stroke-dashoffset="0"    stroke-linecap="round"/>
          <circle cx="442" cy="100" r="38" stroke="url(#bB)"  stroke-width="14" fill="none" stroke-dasharray="57 182" stroke-dashoffset="-88"   stroke-linecap="round"/>
          <circle cx="442" cy="100" r="38" stroke="#c8a439"   stroke-width="14" fill="none" stroke-dasharray="35 204" stroke-dashoffset="-147"  stroke-linecap="round"/>
          <!-- center -->
          <text x="442" y="96"  text-anchor="middle" font-size="15" font-weight="800" fill="#174334" font-family="Avenir Next,Segoe UI,sans-serif">98%</text>
          <text x="442" y="108" text-anchor="middle" font-size="7"  fill="#6a9a7a" font-family="Avenir Next,Segoe UI,sans-serif">fulfilled</text>
          <!-- legend -->
          <rect x="390" y="152" width="9" height="9" rx="2.5" fill="#6dbf00"/>
          <text x="404" y="161" font-size="8.5" fill="#4a6a5a" font-family="Avenir Next,Segoe UI,sans-serif">Dietician</text>
          <rect x="390" y="166" width="9" height="9" rx="2.5" fill="#1a9fc0"/>
          <text x="404" y="175" font-size="8.5" fill="#4a6a5a" font-family="Avenir Next,Segoe UI,sans-serif">Doctor</text>
          <rect x="390" y="180" width="9" height="9" rx="2.5" fill="#c8a439"/>
          <text x="404" y="189" font-size="8.5" fill="#4a6a5a" font-family="Avenir Next,Segoe UI,sans-serif">Other</text>
        </svg>
      </div>
    </div>
  </section>

  <section class="card">
    <div class="header-row">
      <div>
        <h2>Export your report.</h2>
      </div>
    </div>

    <form id="form">
      <!-- Minimal account icon -->
      <div style="display:flex;align-items:center;gap:14px;padding:14px 16px;margin-bottom:16px;border-radius:14px;background:rgba(255,255,255,0.08);border:1px solid rgba(255,255,255,0.14);">
        <svg width="40" height="40" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg" style="flex-shrink:0;">
          <rect width="40" height="40" rx="10" fill="rgba(255,255,255,0.12)"/>
          <!-- Lanyard string: single centered loop -->
          <path d="M20 4 C14 4 14 10 20 10 C26 10 26 4 20 4Z" stroke="rgba(255,255,255,0.55)" stroke-width="1.5" fill="none"/>
          <!-- Clip bar -->
          <rect x="16" y="9" width="8" height="2.5" rx="1.25" fill="rgba(255,255,255,0.55)"/>
          <!-- Card body — perfectly even rect -->
          <rect x="9" y="12" width="22" height="26" rx="4" fill="rgba(255,255,255,0.15)" stroke="rgba(255,255,255,0.75)" stroke-width="1.5"/>
          <!-- Photo area -->
          <rect x="13" y="16" width="8" height="8" rx="2" fill="rgba(255,255,255,0.22)" stroke="rgba(255,255,255,0.40)" stroke-width="1"/>
          <circle cx="17" cy="19" r="2" fill="rgba(255,255,255,0.65)"/>
          <path d="M13 24 Q13 21.5 17 21.5 Q21 21.5 21 24" fill="rgba(255,255,255,0.45)"/>
          <!-- Name line -->
          <rect x="13" y="27" width="14" height="2" rx="1" fill="rgba(255,255,255,0.60)"/>
          <!-- Role line -->
          <rect x="13" y="31" width="10" height="1.5" rx="0.75" fill="rgba(255,255,255,0.35)"/>
        </svg>
        <div>
          <div style="font-size:0.82rem;font-weight:700;color:#fff;line-height:1.3;">Sign in with your DocOnline account</div>
          <div style="font-size:0.75rem;color:rgba(255,255,255,0.50);margin-top:2px;">Credentials are used only by your local server</div>
        </div>
      </div>

      <div class="field-grid">
        <div class="field">
          <label for="email">Email</label>
          <input type="email" id="email" name="email" placeholder="name@doconline.com" required autocomplete="username">
        </div>
        <div class="field">
          <label for="password">Password</label>
          <input type="password" id="password" name="password" placeholder="••••••••" required autocomplete="current-password">
        </div>
      </div>

      <div class="row">
        <div class="field">
          <label for="start_date">Start Date</label>
          <input type="date" id="start_date" name="start_date" required>
        </div>
        <div class="field">
          <label for="end_date">End Date</label>
          <input type="date" id="end_date" name="end_date" required>
        </div>
      </div>

      <div id="error-msg"></div>
      <div class="action-bar">
        <button type="submit" id="submit-btn">Fetch Fulfilled Appointments</button>
      </div>

      <!-- Footer trust strip -->
      <div style="margin-top:22px;border-top:1px solid rgba(255,255,255,0.10);padding-top:18px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;">
        <div style="display:flex;flex-direction:column;align-items:flex-start;gap:8px;padding:14px 16px;border-radius:16px;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.10);transition:background 180ms ease;">
          <div style="width:32px;height:32px;border-radius:10px;background:rgba(109,191,0,0.18);display:flex;align-items:center;justify-content:center;">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><path d="M3 8.5l3.5 3.5 6.5-7" stroke="#6dbf00" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </div>
          <div>
            <div style="font-size:0.82rem;font-weight:800;color:#fff;line-height:1.2;">CSV Export</div>
            <div style="font-size:0.72rem;color:rgba(255,255,255,0.45);margin-top:3px;white-space:nowrap;">Spreadsheet, instant open</div>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;align-items:flex-start;gap:8px;padding:14px 16px;border-radius:16px;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.10);">
          <div style="width:32px;height:32px;border-radius:10px;background:rgba(0,93,130,0.22);display:flex;align-items:center;justify-content:center;">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><rect x="2" y="3" width="12" height="10" rx="2.5" stroke="#1a9fc0" stroke-width="1.6"/><path d="M5 7h6M5 10h4" stroke="#1a9fc0" stroke-width="1.4" stroke-linecap="round"/></svg>
          </div>
          <div>
            <div style="font-size:0.82rem;font-weight:800;color:#fff;line-height:1.2;">Runs Locally</div>
            <div style="font-size:0.72rem;color:rgba(255,255,255,0.45);margin-top:3px;white-space:nowrap;">Stays on your machine</div>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;align-items:flex-start;gap:8px;padding:14px 16px;border-radius:16px;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.10);">
          <div style="width:32px;height:32px;border-radius:10px;background:rgba(200,164,57,0.18);display:flex;align-items:center;justify-content:center;">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><path d="M8 2l1.2 3.6H13l-3 2.2 1.1 3.5L8 9.1l-3.1 2.2L6 7.8 3 5.6h3.8z" stroke="#c8a439" stroke-width="1.4" stroke-linejoin="round" fill="none"/></svg>
          </div>
          <div>
            <div style="font-size:0.82rem;font-weight:800;color:#fff;line-height:1.2;">Zero Storage</div>
            <div style="font-size:0.72rem;color:rgba(255,255,255,0.45);margin-top:3px;white-space:nowrap;">Nothing stored, ever</div>
          </div>
        </div>
      </div>
    </form>

    <div id="progress-wrap">
      <div class="progress-panel">
        <div class="progress-top">
          <div class="progress-top-copy">
            <div class="progress-kicker">Live status</div>
            <h3>Preparing your CSV</h3>
          </div>
          <div>
            <div class="progress-percent" id="progress-percent">0%</div>
            <div id="download-wrap">
              <a id="download-btn" href="#">Download CSV</a>
            </div>
          </div>
        </div>
        <div class="progress-track">
          <div class="progress-fill" id="progress-fill"></div>
        </div>
        <div class="progress-caption" id="progress-caption">Waiting to begin.</div>

        <div class="loading-cards">
          <div class="trivia-card">
            <div class="trivia-label">Live insights</div>
            <div class="trivia-body" id="trivia-body">Care, nutrition, and workflow notes.</div>
            <div class="trivia-splash">
              <div class="trivia-pill" id="trivia-pill-1">
                <div class="trivia-pill-label" id="trivia-pill-label-1">Care note</div>
                <div class="trivia-pill-body" id="trivia-pill-body-1">Hydration supports focus and appetite regulation.</div>
              </div>
              <div class="trivia-pill" id="trivia-pill-2">
                <div class="trivia-pill-label" id="trivia-pill-label-2">Practice tip</div>
                <div class="trivia-pill-body" id="trivia-pill-body-2">Consistency usually beats intensity in long-term care.</div>
              </div>
              <div class="trivia-pill" id="trivia-pill-3">
                <div class="trivia-pill-label" id="trivia-pill-label-3">Workflow</div>
                <div class="trivia-pill-body" id="trivia-pill-body-3">Simple reporting workflows improve handoffs across teams.</div>
              </div>
            </div>
            <div class="details-row">
              <button type="button" class="details-toggle" id="details-toggle">Show details</button>
              <div class="spinner" aria-hidden="true"></div>
            </div>
          </div>
        </div>

        <div id="log"></div>
      </div>
    </div>
  </section>
</div>

<script>
// Splash dismiss — wait for the progress bar animation (1.1s delay 0.3s = 1.4s), then fade out
(function() {
  const splash = document.getElementById('splash');
  setTimeout(function() {
    splash.classList.add('hide');
    document.body.classList.remove('splash-active');
    setTimeout(function() { splash.remove(); }, 600);
  }, 1500);
})();

const form = document.getElementById('form');
const emailInput = document.getElementById('email');
const passwordInput = document.getElementById('password');
const submitBtn = document.getElementById('submit-btn');
const progressWrap = document.getElementById('progress-wrap');
const log = document.getElementById('log');
const downloadWrap = document.getElementById('download-wrap');
const downloadBtn = document.getElementById('download-btn');
const errorMsg = document.getElementById('error-msg');
const progressFill = document.getElementById('progress-fill');
const progressPercent = document.getElementById('progress-percent');
const progressCaption = document.getElementById('progress-caption');
const detailsToggle = document.getElementById('details-toggle');
const triviaPills = [
  document.getElementById('trivia-pill-1'),
  document.getElementById('trivia-pill-2'),
  document.getElementById('trivia-pill-3'),
];

let triviaInterval;

// ── Form submission ──
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  errorMsg.style.display = 'none';
  document.body.classList.add('is-loading');

  const formData = new FormData(form);
  const data = Object.fromEntries(formData.entries());

  // Reset UI
  progressFill.style.width = '0%';
  progressPercent.textContent = '0%';
  progressCaption.textContent = 'Initiating export...';
  log.innerHTML = '';
  log.classList.remove('show');
  detailsToggle.textContent = 'Show details';
  downloadWrap.style.display = 'none';
  downloadBtn.removeAttribute('href');

  try {
    const startResponse = await fetch('/api/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });

    if (!startResponse.ok) {
      const error = await startResponse.json();
      throw new Error(error.error || 'Failed to start export.');
    }

    const { job_id } = await startResponse.json();
    pollStatus(job_id);
    startTrivia();

  } catch (err) {
    errorMsg.textContent = err.message;
    errorMsg.style.display = 'block';
    document.body.classList.remove('is-loading');
  }
});

function pollStatus(jobId) {
  const interval = setInterval(async () => {
    try {
      const statusResponse = await fetch(`/api/status?job_id=${jobId}`);
      if (!statusResponse.ok) {
        throw new Error('Could not fetch status.');
      }
      const result = await statusResponse.json();

      // Update progress
      const percent = Math.round(result.progress * 100);
      progressFill.style.width = `${percent}%`;
      progressPercent.textContent = `${percent}%`;
      progressCaption.textContent = result.message || ' ';

      // Update log
      if (result.log) {
        const logEntry = document.createElement('div');
        logEntry.className = `log-${result.log.level}`;
        logEntry.textContent = result.log.message;
        log.appendChild(logEntry);
        log.scrollTop = log.scrollHeight;
      }

      if (result.done) {
        clearInterval(interval);
        stopTrivia();
        progressCaption.textContent = "Export complete!";
        if (result.csv_path) {
          downloadBtn.href = result.csv_path;
          downloadWrap.style.display = 'block';
        } else {
           progressCaption.textContent = "Export failed. Check details.";
        }
      }
    } catch (err) {
      clearInterval(interval);
      stopTrivia();
      progressCaption.textContent = `Error: ${err.message}`;
      log.innerHTML += `<div class="log-error">Polling failed: ${err.message}</div>`;
    }
  }, 1000);
}

function startTrivia() {
  let triviaIndex = 0;
  const updateTrivia = () => {
    triviaPills.forEach((pill, i) => {
      const dataIndex = (triviaIndex + i) % triviaData.length;
      const item = triviaData[dataIndex];
      pill.querySelector('.trivia-pill-label').textContent = item.label;
      pill.querySelector('.trivia-pill-body').textContent = item.body;
      pill.classList.remove('flash');
      void pill.offsetWidth; // Trigger reflow
      pill.classList.add('flash');
    });
    triviaIndex = (triviaIndex + 1) % triviaData.length;
  };
  updateTrivia();
  triviaInterval = setInterval(updateTrivia, 4000);
}

function stopTrivia() {
  clearInterval(triviaInterval);
}

detailsToggle.addEventListener('click', () => {
  const isHidden = !log.classList.contains('show');
  log.classList.toggle('show');
  detailsToggle.textContent = isHidden ? 'Hide details' : 'Show details';
});

// Set default dates
const today = new Date();
const weekAgo = new Date(today); weekAgo.setDate(today.getDate() - 7);
document.getElementById('end_date').value = today.toISOString().slice(0, 10);
document.getElementById('start_date').value = weekAgo.toISOString().slice(0, 10);

const triviaData = [
  { label: "Care note", body: "Hydration supports focus and appetite regulation." },
  { label: "Practice tip", body: "Consistency usually beats intensity in long-term care." },
  { label: "Workflow", body: "Simple reporting workflows improve handoffs across teams." },
  { label: "Insight", body: "A balanced diet can significantly improve mental clarity." },
  { label: "Follow-up", body: "Regular follow-ups increase patient adherence to plans." },
  { label: "Wellbeing", body: "Sleep is a critical component of metabolic health." },
];

</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# HTTP request handler
# ---------------------------------------------------------------------------

import uuid
import mimetypes


class Handler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass  # suppress default access log

    # ── routing ──────────────────────────────────────────────────────────
    def do_GET(self):
        parsed = parse.urlparse(self.path)
        if parsed.path in ('/', ''):
            self._serve_html()
        elif parsed.path == '/api/status':
            self._api_status(parsed.query)
        elif parsed.path == '/download':
            self._serve_download(parsed.query)
        else:
            self._send_json({'error': 'Not found'}, 404)

    def do_POST(self):
        parsed = parse.urlparse(self.path)
        if parsed.path == '/api/start':
            self._api_start()
        else:
            self._send_json({'error': 'Not found'}, 404)

    # ── helpers ───────────────────────────────────────────────────────────
    def _serve_html(self):
        body = HTML.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(length)
        return json.loads(raw)

    # ── /api/start ────────────────────────────────────────────────────────
    def _api_start(self):
        try:
            data = self._read_json_body()
            email = data.get('email', '').strip()
            password = data.get('password', '').strip()
            start_date = data.get('start_date', '').strip()
            end_date = data.get('end_date', '').strip()

            if not all([email, password, start_date, end_date]):
                self._send_json({'error': 'All fields are required.'}, 400)
                return

            job_id = str(uuid.uuid4())
            q: queue.Queue = queue.Queue()
            with _jobs_lock:
                _jobs[job_id] = {'queue': q, 'csv_path': None, 'done': False, 'progress': 0.0, 'message': ''}

            t = threading.Thread(
                target=_run_export,
                args=(job_id, email, password, start_date, end_date),
                daemon=True,
            )
            t.start()

            self._send_json({'job_id': job_id})
        except Exception as exc:
            self._send_json({'error': str(exc)}, 500)

    # ── /api/status ───────────────────────────────────────────────────────
    def _api_status(self, query_string: str):
        params = dict(parse.parse_qsl(query_string))
        job_id = params.get('job_id', '')
        with _jobs_lock:
            job = _jobs.get(job_id)
        if job is None:
            self._send_json({'error': 'Unknown job'}, 404)
            return

        # Drain one log entry
        log_entry = None
        try:
            log_entry = job['queue'].get_nowait()
        except queue.Empty:
            pass

        resp: Dict[str, Any] = {
            'progress': job['progress'],
            'message': job['message'],
            'done': job['done'],
        }
        if log_entry:
            resp['log'] = log_entry
        if job['done'] and job['csv_path']:
            filename = os.path.basename(job['csv_path'])
            resp['csv_path'] = f'/download?job_id={job_id}&filename={parse.quote(filename)}'

        self._send_json(resp)

    # ── /download ─────────────────────────────────────────────────────────
    def _serve_download(self, query_string: str):
        params = dict(parse.parse_qsl(query_string))
        job_id = params.get('job_id', '')
        with _jobs_lock:
            job = _jobs.get(job_id)
        if job is None or not job.get('csv_path'):
            self._send_json({'error': 'File not ready'}, 404)
            return

        path = job['csv_path']
        if not os.path.isfile(path):
            self._send_json({'error': 'File not found on disk'}, 404)
            return

        filename = os.path.basename(path)
        with open(path, 'rb') as f:
            body = f.read()
        self.send_response(200)
        self.send_header('Content-Type', 'text/csv; charset=utf-8')
        self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


# ---------------------------------------------------------------------------
# Export worker (runs in background thread)
# ---------------------------------------------------------------------------

def _push(job_id: str, level: str, message: str, progress: float, caption: str = ''):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        return
    job['queue'].put({'level': level, 'message': message})
    job['progress'] = progress
    job['message'] = caption or message


def _run_export(job_id: str, email: str, password: str, start_date: str, end_date: str):
    try:
        _push(job_id, 'info', 'Logging in…', 0.05, 'Logging in…')
        auth_headers = login(email, password)

        _push(job_id, 'info', 'Fetching appointments…', 0.20, 'Fetching appointments…')
        start_dt = datetime.datetime.strptime(start_date, '%Y-%m-%d').date()
        end_dt   = datetime.datetime.strptime(end_date,   '%Y-%m-%d').date()

        rows = fetch_fulfilled_in_range(auth_headers, start_dt, end_dt)
        _push(job_id, 'info', f'{len(rows)} fulfilled records found.', 0.70, f'Processing {len(rows)} records…')

        _push(job_id, 'info', 'Fetching appointment details…', 0.75, 'Fetching details…')
        start_label = start_dt.strftime('%d%m%Y')
        end_label   = end_dt.strftime('%d%m%Y')
        csv_path = os.path.join(
            os.path.dirname(__file__),
            f'fulfilled_appointments_{start_label}_{end_label}.csv',
        )
        write_csv(rows, csv_path, auth_headers)

        with _jobs_lock:
            _jobs[job_id]['csv_path'] = csv_path
            _jobs[job_id]['progress'] = 1.0
            _jobs[job_id]['message'] = 'Export complete!'
            _jobs[job_id]['done'] = True
        _push(job_id, 'done', f'Done — {len(rows)} records saved.', 1.0, 'Export complete!')

        with _jobs_lock:
            _jobs[job_id]['csv_path'] = csv_path
            _jobs[job_id]['progress'] = 1.0
            _jobs[job_id]['message'] = 'Export complete!'
            _jobs[job_id]['done'] = True
        _push(job_id, 'done', f'Done — {len(rows)} records saved.', 1.0, 'Export complete!')

    except Exception as exc:
        with _jobs_lock:
            job = _jobs.get(job_id)
            if job:
                job['done'] = True
                job['message'] = f'Error: {exc}'
                job['progress'] = 0.0
        _push(job_id, 'error', f'Export failed: {exc}', 0.0, f'Error: {exc}')


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    server = HTTPServer(('127.0.0.1', PORT), Handler)
    url = f'http://localhost:{PORT}'
    print(f'DocOnline Exporter → {url}')
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nServer stopped.')


if __name__ == '__main__':
    main()
