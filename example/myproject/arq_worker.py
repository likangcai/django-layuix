# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @FileName  : arq_worker.py
# -----------------------------
"""示例项目的 ARQ worker 入口：python -m arq myproject.arq_worker.WorkerSettings。"""
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')

import django

django.setup()

from django_layuix.integrations.arq import build_worker_settings

WorkerSettings = build_worker_settings()
