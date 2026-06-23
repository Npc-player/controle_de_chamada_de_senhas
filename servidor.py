import os
import sys
import time
import threading
import logging
import gc
import socket
import csv
import urllib.request
import json
from functools import wraps
from logging.handlers import RotatingFileHandler
from collections import deque
from datetime import datetime, timedelta

import requests

# Flask e extensões
from flask import Flask, render_template, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_cors import CORS
from PIL import Image, ImageDraw, ImageFont

# PyQt5 para interface gráfica
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QGridLayout, QLabel, QPushButton,
                             QTextEdit, QMessageBox, QFrame, QDialog, QListWidget,
                             QListWidgetItem, QSplitter, QFormLayout)
from PyQt5.QtCore import Qt, QTimer, QThread, pyqtSignal, QMutex, QMutexLocker
from PyQt5.QtGui import QPixmap, QFont, QIcon, QColor

# =============================================================
# CONFIGURAÇÕES GLOBAIS
# =============================================================
TOKEN_FILE = 'token.conf'
REPO_OWNER = "Npc-player"
REPO_NAME = "controle_de_chamada_de_senhas"
GITHUB_API_RELEASES = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/releases/latest"

DEV_INFO = {
    "versao": "1.1.0",
    "data_versao": "Junho/2026",
    "descricao": "Gestão de atendimento e emissão de senhas. CASA CAI",
    "orgao_responsavel": "Secretaria Municipal de Desenvolvimento e Assistência Social (SEDEAS)",
    "chefe_vigilancia": "Rafael Garcia Morcillo Junior",
    "desenvolvimento": "Nelson Carvalho - nelson77carvalho@gmail.com",
    "colaboradores": "À toda equipe SEDEAS e Casa CAI",
    "ano": "2026"
}

# =============================================================
# FILA DE EVENTOS PARA A INTERFACE
# =============================================================
event_queue = deque(maxlen=100)
event_queue_lock = threading.Lock()

def add_event(event_type, ticket, queue_type=None, guiche=None, name=None):
    """
    Adiciona um evento à fila para exibição na interface.
    - event_type: 'emitida' ou 'chamada'
    - ticket: código da senha
    - queue_type: 'reception' ou 'scheduled'
    - guiche: identificador do guichê (para chamadas)
    - name: nome do cliente (opcional)
    """
    with event_queue_lock:
        now = datetime.now()
        date_str = now.strftime('%d/%m')
        time_str = now.strftime('%H:%M')
        
        # Traduz o nome da fila
        if queue_type == 'reception':
            queue_display = "RECEPÇÃO"
        elif queue_type == 'scheduled':
            queue_display = "AGENDADO"
        else:
            queue_display = queue_type if queue_type else ""
        
        # Monta o detalhe com base no tipo de evento
        if event_type == 'emitida':
            details = f"Fila: {queue_display}"
        elif event_type == 'chamada':
            details = f"Guichê: {guiche if guiche else 'Recepção'}"
        else:
            details = ""
        
        event_queue.append({
            'date': date_str,
            'time': time_str,
            'type': event_type,
            'ticket': ticket,
            'name': name,
            'details': details,
            'queue_type': queue_type
        })

# =============================================================
# GERENCIAMENTO DO TOKEN
# =============================================================
def load_token():
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, 'r', encoding='utf-8') as f:
            token = f.read().strip()
        print(f"🔑 Token carregado de {TOKEN_FILE}")
        return token
    else:
        token = "casacai2026token"
        with open(TOKEN_FILE, 'w', encoding='utf-8') as f:
            f.write(token)
        print(f"⚠️ Token padrão criado: {token}")
        return token

SECRET_TOKEN = load_token()

# =============================================================
# FUNÇÃO PARA OBTER IP LOCAL
# =============================================================
def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

# =============================================================
# CONFIGURAÇÃO DE LOG
# =============================================================
log_dir = 'logs'
if not os.path.exists(log_dir):
    os.makedirs(log_dir)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

file_handler = RotatingFileHandler(
    os.path.join(log_dir, 'casacai.log'),
    maxBytes=10485760,
    backupCount=5,
    encoding='utf-8'
)
file_handler.setLevel(logging.INFO)

error_handler = RotatingFileHandler(
    os.path.join(log_dir, 'casacai_error.log'),
    maxBytes=5242880,
    backupCount=3,
    encoding='utf-8'
)
error_handler.setLevel(logging.ERROR)

console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)

formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
file_handler.setFormatter(formatter)
error_handler.setFormatter(formatter)
console_handler.setFormatter(formatter)

logger.addHandler(file_handler)
logger.addHandler(error_handler)
logger.addHandler(console_handler)
logger.propagate = False

# =============================================================
# IMPRESSÃO USB - VERSÃO COM FORMATO EXATO DO EMISSOR-COPIA.HTML
# =============================================================
try:
    import win32print
    HAS_WIN32PRINT = True
except ImportError:
    HAS_WIN32PRINT = False
    print("⚠️ win32print não disponível. Impressão USB não funcionará.")

def get_printer_name():
    if not HAS_WIN32PRINT:
        return None
    try:
        printers = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)
        for printer in printers:
            name = printer[2]
            if 'USB' in name or 'Thermal' in name or 'POS' in name or 'EPSON' in name:
                return name
        if printers:
            return printers[0][2]
        return None
    except:
        return None

def print_ticket_usb(ticket, name=None, queue_type=None):
    """
    Imprime o ticket com formato exato do emissor-copia.html e main.py:
    - Largura 80mm
    - Centralizado
    - Fonte Courier New (simulado via ESC/POS)
    - Cabeçalho "CASA CAI" em negrito e tamanho 14pt (fonte dupla)
    - Separadores com 32 "=" (igual ao main.py)
    - Rótulo "SENHA" em negrito e fonte dupla
    - Número da senha em 28pt, negrito, fonte dupla, com espaçamento
    - Data/hora no formato brasileiro
    - Rodapé "AGUARDE NO PAINEL"
    - Comando de corte único (igual ao main.py)
    """
    if not HAS_WIN32PRINT:
        return False, "win32print não disponível"
    
    try:
        printer_name = get_printer_name()
        if not printer_name:
            return False, "Nenhuma impressora encontrada"

        now = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
        
        # ============================================================
        # COMANDOS ESC/POS (MESMOS DO MAIN.PY)
        # ============================================================
        ESC = b'\x1B'
        GS = b'\x1D'
        
        INIT = ESC + b'@'
        CENTER = ESC + b'a' + b'\x01'
        BOLD_ON = ESC + b'E' + b'\x01'
        BOLD_OFF = ESC + b'E' + b'\x00'
        DOUBLE_BOTH = GS + b'!' + b'\x11'  # Fonte dupla altura + largura
        NORMAL = GS + b'!' + b'\x00'
        CUT = GS + b'V' + b'\x42' + b'\x00'  # Corte único
        
        # ============================================================
        # CONSTRUÇÃO DO RECIBO
        # ============================================================
        data = bytearray()
        
        # Inicializa
        data.extend(INIT)
        
        # Centraliza
        data.extend(CENTER)
        
        # Título "CASA CAI" (negrito + fonte dupla)
        data.extend(BOLD_ON)
        data.extend(DOUBLE_BOTH)
        data.extend("CASA CAI\n".encode('cp850', errors='replace'))
        data.extend(BOLD_OFF)
        data.extend(NORMAL)
        
        # Linha separadora (32 "=" - igual ao main.py)
        data.extend(CENTER)
        data.extend(("=" * 32 + "\n").encode('cp850', errors='replace'))
        
        # "SENHA" (negrito + fonte dupla)
        data.extend(DOUBLE_BOTH)
        data.extend(BOLD_ON)
        data.extend("SENHA\n".encode('cp850', errors='replace'))
        data.extend(NORMAL)
        
        # Número da senha (negrito + fonte dupla + espaçamento)
        data.extend(DOUBLE_BOTH)
        data.extend(BOLD_ON)
        spaced_ticket = f"\n   {ticket}   \n\n".encode('cp850', errors='replace')
        data.extend(spaced_ticket)
        data.extend(NORMAL)
        data.extend(BOLD_OFF)
        
        # Linha separadora
        data.extend(CENTER)
        data.extend(("=" * 32 + "\n").encode('cp850', errors='replace'))
        
        # Data
        data.extend(f"Data: {now}\n".encode('cp850', errors='replace'))
        
        # Linha separadora
        data.extend(("=" * 32 + "\n").encode('cp850', errors='replace'))
        
        # Rodapé
        data.extend("\nAGUARDE NO PAINEL\n".encode('cp850', errors='replace'))
        
        # Pular linhas
        data.extend("\n\n\n\n".encode('cp850', errors='replace'))
        
        # ============================================================
        # CORTE ÚNICO (IGUAL AO MAIN.PY)
        # ============================================================
        data.extend(CUT)
        
        # ============================================================
        # ENVIA OS DADOS PARA A IMPRESSORA
        # ============================================================
        hprinter = win32print.OpenPrinter(printer_name)
        try:
            job_id = win32print.StartDocPrinter(hprinter, 1, ("Ticket", None, "RAW"))
            try:
                win32print.StartPagePrinter(hprinter)
                win32print.WritePrinter(hprinter, bytes(data))
                win32print.EndPagePrinter(hprinter)
            finally:
                win32print.EndDocPrinter(hprinter)
        finally:
            win32print.ClosePrinter(hprinter)
        
        return True, "Impressão enviada com sucesso"
    except Exception as e:
        return False, f"Erro na impressão: {str(e)}"

# =============================================================
# ARMAZENAMENTO EM CSV
# =============================================================
CSV_DIR = 'atendimentos'
CSV_FILE = os.path.join(CSV_DIR, 'atendimentos.csv')

def ensure_csv_dir():
    if not os.path.exists(CSV_DIR):
        os.makedirs(CSV_DIR)

def init_csv():
    ensure_csv_dir()
    if not os.path.exists(CSV_FILE):
        with open(CSV_FILE, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(['Data/Hora', 'Senha', 'Nome', 'Fila', 'Guichê', 'Tipo'])

def save_call_to_csv(ticket, name, queue_type, guiche, call_type='chamada'):
    try:
        init_csv()
        now = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
        with open(CSV_FILE, 'a', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow([now, ticket, name or '', queue_type or 'reception', guiche or '', call_type])
        return True
    except Exception as e:
        logger.error(f"Erro ao salvar CSV: {e}")
        return False

def get_recent_calls(days=10):
    try:
        init_csv()
        if not os.path.exists(CSV_FILE):
            return []
        
        cutoff = datetime.now() - timedelta(days=days)
        recent_calls = []
        
        with open(CSV_FILE, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            header = next(reader, None)
            for row in reader:
                if len(row) >= 6:
                    try:
                        call_date = datetime.strptime(row[0], '%d/%m/%Y %H:%M:%S')
                        if call_date >= cutoff:
                            recent_calls.append({
                                'datetime': row[0],
                                'ticket': row[1],
                                'name': row[2],
                                'queue': row[3],
                                'guiche': row[4],
                                'type': row[5] if len(row) > 5 else 'chamada'
                            })
                    except ValueError:
                        continue
        return recent_calls
    except Exception as e:
        logger.error(f"Erro ao ler CSV: {e}")
        return []

# =============================================================
# GERENCIADOR DE SENHAS (TICKET MANAGER)
# =============================================================
MAX_PENDING_TICKETS = 300
MAX_HISTORY_SIZE = 100
CALL_COOLDOWN = 2

class Ticket:
    __slots__ = ('code', 'priority', 'timestamp', 'name', 'queue_type')
    def __init__(self, code, priority=False, timestamp=None, name=None, queue_type='reception'):
        self.code = code
        self.priority = priority
        self.timestamp = timestamp or time.time()
        self.name = name
        self.queue_type = queue_type

class TicketManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.reception_normal_counter = 0
        self.reception_priority_counter = 0
        self.scheduled_normal_counter = 0
        self.scheduled_priority_counter = 0

        self.reception_priority_queue = deque()
        self.reception_normal_queue = deque()
        self.scheduled_priority_queue = deque()
        self.scheduled_normal_queue = deque()

        self.tickets = {}
        self.history = deque(maxlen=MAX_HISTORY_SIZE)
        self.last_by_queue = {'reception': None, 'guiche': None}
        self.last_call_time = 0
        self.last_guiche = None
        self.last_ticket = None
        self.last_name = None
        self.last_queue_type = None
        self.call_counter = 0
        self.start_time = time.time()
        logger.info("TicketManager com duas filas e prefixos RC/RP/AN/AP inicializado")

    def _generate_auto_code(self, queue_type, priority):
        if queue_type == 'reception':
            if priority:
                self.reception_priority_counter += 1
                return f"RP{self.reception_priority_counter:03d}"
            else:
                self.reception_normal_counter += 1
                return f"RC{self.reception_normal_counter:03d}"
        else:
            if priority:
                self.scheduled_priority_counter += 1
                return f"AP{self.scheduled_priority_counter:03d}"
            else:
                self.scheduled_normal_counter += 1
                return f"AN{self.scheduled_normal_counter:03d}"

    def emit_ticket(self, code=None, priority=False, name=None, queue_type='reception'):
        with self.lock:
            total_pending = (len(self.reception_priority_queue) + len(self.reception_normal_queue) +
                             len(self.scheduled_priority_queue) + len(self.scheduled_normal_queue))
            if total_pending >= MAX_PENDING_TICKETS:
                return None, f"Sistema lotado. {total_pending} senhas aguardando."

            if code is None:
                code = self._generate_auto_code(queue_type, priority)
            else:
                if not self._is_valid_code(code):
                    return None, "Código inválido. Use apenas letras e números."
                if code in self.tickets:
                    return None, f"Código {code} já existe."
                code_upper = code.upper()
                if code_upper.startswith('RC'):
                    queue_type = 'reception'; priority = False
                elif code_upper.startswith('RP'):
                    queue_type = 'reception'; priority = True
                elif code_upper.startswith('AN'):
                    queue_type = 'scheduled'; priority = False
                elif code_upper.startswith('AP'):
                    queue_type = 'scheduled'; priority = True
                elif code_upper.startswith('N'):
                    queue_type = 'reception'; priority = False
                elif code_upper.startswith('R'):
                    queue_type = 'reception'; priority = True
                elif code_upper.startswith('G'):
                    queue_type = 'scheduled'; priority = False
                elif code_upper.startswith('A'):
                    queue_type = 'scheduled'; priority = True

            if name:
                name = name.strip()[:50]
                name = ''.join(c for c in name if c.isprintable() and c not in '<>')

            ticket = Ticket(code, priority, name=name, queue_type=queue_type)
            self.tickets[code] = ticket

            if queue_type == 'reception':
                if priority:
                    self.reception_priority_queue.append(code)
                else:
                    self.reception_normal_queue.append(code)
            else:
                if priority:
                    self.scheduled_priority_queue.append(code)
                else:
                    self.scheduled_normal_queue.append(code)

            logger.info(f"Senha emitida: {code} (fila: {queue_type}, prioridade: {priority})")
            # Adicionar evento à fila da interface (com nome)
            add_event('emitida', code, queue_type=queue_type, name=name)
            return code, None

    def _is_valid_code(self, code):
        import re
        return bool(re.match(r'^[A-Za-z0-9]{1,10}$', code))

    def emit_multiple_tickets(self, quantity, priority=False, queue_type='reception'):
        with self.lock:
            emitted = []
            for i in range(quantity):
                total_pending = (len(self.reception_priority_queue) + len(self.reception_normal_queue) +
                                 len(self.scheduled_priority_queue) + len(self.scheduled_normal_queue))
                if total_pending >= MAX_PENDING_TICKETS:
                    break
                code = self._generate_auto_code(queue_type, priority)
                ticket = Ticket(code, priority, queue_type=queue_type)
                self.tickets[code] = ticket
                if queue_type == 'reception':
                    if priority:
                        self.reception_priority_queue.append(code)
                    else:
                        self.reception_normal_queue.append(code)
                else:
                    if priority:
                        self.scheduled_priority_queue.append(code)
                    else:
                        self.scheduled_normal_queue.append(code)
                emitted.append(code)
                # Lote sem nome
                add_event('emitida', code, queue_type=queue_type, name=None)
            return emitted

    def _pop_next_code(self, atendente_tipo):
        if atendente_tipo == 'reception':
            if self.reception_priority_queue:
                return self.reception_priority_queue.popleft()
            elif self.reception_normal_queue:
                return self.reception_normal_queue.popleft()
        else:
            if self.scheduled_priority_queue:
                return self.scheduled_priority_queue.popleft()
            elif self.scheduled_normal_queue:
                return self.scheduled_normal_queue.popleft()
        return None

    def call_next(self, guiche="", atendente_tipo='reception'):
        with self.lock:
            now = time.time()
            if now - self.last_call_time < CALL_COOLDOWN:
                return None, None, CALL_COOLDOWN - (now - self.last_call_time)

            next_code = self._pop_next_code(atendente_tipo)
            if next_code is None:
                return None, None, 0

            ticket = self.tickets.pop(next_code, None)
            name = ticket.name if ticket else None

            self.history.append({'code': next_code, 'name': name, 'queue_type': atendente_tipo, 'guiche': guiche})
            self.last_call_time = now
            self.last_ticket = next_code
            self.last_name = name
            self.last_guiche = guiche
            self.last_queue_type = atendente_tipo
            self.call_counter += 1

            self.last_by_queue[atendente_tipo] = {'code': next_code, 'name': name, 'guiche': guiche}

            save_call_to_csv(next_code, name, atendente_tipo, guiche, 'chamada')
            add_event('chamada', next_code, queue_type=atendente_tipo, guiche=guiche)
            return next_code, name, 0

    def repeat_last(self, guiche="", atendente_tipo='reception'):
        with self.lock:
            now = time.time()
            if now - self.last_call_time < CALL_COOLDOWN:
                return None, None, CALL_COOLDOWN - (now - self.last_call_time)

            last = self.last_by_queue.get(atendente_tipo)
            if not last or not last['code']:
                return None, None, f"Nenhuma senha chamada nesta fila ({atendente_tipo})"

            self.last_call_time = now
            self.last_ticket = last['code']
            self.last_name = last['name']
            self.last_guiche = guiche if guiche else last['guiche']
            self.last_queue_type = atendente_tipo
            self.call_counter += 1

            self.history.append({'code': last['code'], 'name': last['name'], 'queue_type': atendente_tipo, 'guiche': self.last_guiche, 'repeat': True})

            save_call_to_csv(last['code'], last['name'], atendente_tipo, self.last_guiche, 'repeticao')
            add_event('chamada', last['code'], queue_type=atendente_tipo, guiche=guiche)
            return last['code'], last['name'], 0

    def call_specific(self, code, guiche="", atendente_tipo='reception'):
        with self.lock:
            now = time.time()
            if now - self.last_call_time < CALL_COOLDOWN:
                return None, None, CALL_COOLDOWN - (now - self.last_call_time)

            if code not in self.tickets:
                return None, None, "Código não encontrado"

            ticket = self.tickets[code]
            for q in [self.reception_priority_queue, self.reception_normal_queue,
                      self.scheduled_priority_queue, self.scheduled_normal_queue]:
                if code in q:
                    q.remove(code)
                    break

            if ticket.queue_type == 'reception':
                if ticket.priority:
                    self.reception_priority_queue.appendleft(code)
                else:
                    self.reception_normal_queue.appendleft(code)
            else:
                if ticket.priority:
                    self.scheduled_priority_queue.appendleft(code)
                else:
                    self.scheduled_normal_queue.appendleft(code)

            next_code = self._pop_next_code(atendente_tipo)
            if next_code != code:
                return None, None, "Não foi possível chamar esta senha agora"

            ticket = self.tickets.pop(next_code, None)
            name = ticket.name if ticket else None

            self.history.append({'code': next_code, 'name': name, 'queue_type': atendente_tipo, 'guiche': guiche})
            self.last_call_time = now
            self.last_ticket = next_code
            self.last_name = name
            self.last_guiche = guiche
            self.last_queue_type = atendente_tipo
            self.call_counter += 1

            self.last_by_queue[atendente_tipo] = {'code': next_code, 'name': name, 'guiche': guiche}

            save_call_to_csv(next_code, name, atendente_tipo, guiche, 'especifica')
            add_event('chamada', next_code, queue_type=atendente_tipo, guiche=guiche)
            return next_code, name, 0

    def get_pending_tickets(self):
        with self.lock:
            pending = []
            for code in self.reception_priority_queue:
                ticket = self.tickets.get(code)
                if ticket:
                    pending.append({
                        "code": code,
                        "priority": True,
                        "timestamp": ticket.timestamp,
                        "datetime": datetime.fromtimestamp(ticket.timestamp).strftime("%d/%m/%Y %H:%M:%S"),
                        "name": ticket.name,
                        "queue": "Recepção"
                    })
            for code in self.reception_normal_queue:
                ticket = self.tickets.get(code)
                if ticket:
                    pending.append({
                        "code": code,
                        "priority": False,
                        "timestamp": ticket.timestamp,
                        "datetime": datetime.fromtimestamp(ticket.timestamp).strftime("%d/%m/%Y %H:%M:%S"),
                        "name": ticket.name,
                        "queue": "Recepção"
                    })
            for code in self.scheduled_priority_queue:
                ticket = self.tickets.get(code)
                if ticket:
                    pending.append({
                        "code": code,
                        "priority": True,
                        "timestamp": ticket.timestamp,
                        "datetime": datetime.fromtimestamp(ticket.timestamp).strftime("%d/%m/%Y %H:%M:%S"),
                        "name": ticket.name,
                        "queue": "Agendado"
                    })
            for code in self.scheduled_normal_queue:
                ticket = self.tickets.get(code)
                if ticket:
                    pending.append({
                        "code": code,
                        "priority": False,
                        "timestamp": ticket.timestamp,
                        "datetime": datetime.fromtimestamp(ticket.timestamp).strftime("%d/%m/%Y %H:%M:%S"),
                        "name": ticket.name,
                        "queue": "Agendado"
                    })
            return pending

    def update_ticket_priority(self, code, priority):
        with self.lock:
            if code not in self.tickets:
                return False, "Senha não encontrada"
            ticket = self.tickets[code]
            old_priority = ticket.priority
            if old_priority == priority:
                return True, None
            if ticket.queue_type == 'reception':
                if old_priority:
                    self.reception_priority_queue.remove(code)
                else:
                    self.reception_normal_queue.remove(code)
            else:
                if old_priority:
                    self.scheduled_priority_queue.remove(code)
                else:
                    self.scheduled_normal_queue.remove(code)
            ticket.priority = priority
            if ticket.queue_type == 'reception':
                if priority:
                    self.reception_priority_queue.append(code)
                else:
                    self.reception_normal_queue.append(code)
            else:
                if priority:
                    self.scheduled_priority_queue.append(code)
                else:
                    self.scheduled_normal_queue.append(code)
            return True, None

    def delete_ticket(self, code):
        with self.lock:
            if code not in self.tickets:
                return False, "Senha não encontrada"
            ticket = self.tickets[code]
            if ticket.queue_type == 'reception':
                if ticket.priority:
                    self.reception_priority_queue.remove(code)
                else:
                    self.reception_normal_queue.remove(code)
            else:
                if ticket.priority:
                    self.scheduled_priority_queue.remove(code)
                else:
                    self.scheduled_normal_queue.remove(code)
            del self.tickets[code]
            return True, None

    def get_status(self):
        with self.lock:
            now = time.time()
            remaining = max(0, CALL_COOLDOWN - (now - self.last_call_time))

            history_list = list(self.history)
            last_calls = []
            for item in reversed(history_list[-10:]):
                last_calls.append({
                    'code': item['code'],
                    'name': item['name']
                })

            return {
                "current_ticket": self.last_ticket,
                "current_name": self.last_name,
                "last_calls": last_calls,
                "queue_length": (len(self.reception_priority_queue) + len(self.reception_normal_queue) +
                                 len(self.scheduled_priority_queue) + len(self.scheduled_normal_queue)),
                "priority_count": (len(self.reception_priority_queue) + len(self.scheduled_priority_queue)),
                "normal_count": (len(self.reception_normal_queue) + len(self.scheduled_normal_queue)),
                "reception_count": len(self.reception_priority_queue) + len(self.reception_normal_queue),
                "scheduled_count": len(self.scheduled_priority_queue) + len(self.scheduled_normal_queue),
                "reception_priority_count": len(self.reception_priority_queue),
                "reception_normal_count": len(self.reception_normal_queue),
                "scheduled_priority_count": len(self.scheduled_priority_queue),
                "scheduled_normal_count": len(self.scheduled_normal_queue),
                "remaining_seconds": remaining,
                "history": [h['code'] for h in history_list[-20:]],
                "history_with_names": [{'code': h['code'], 'name': h.get('name', '')} for h in history_list[-20:]],
                "last_guiche": self.last_guiche,
                "last_ticket": self.last_ticket,
                "last_name": self.last_name,
                "call_counter": self.call_counter,
                "uptime_seconds": int(now - self.start_time)
            }

manager = TicketManager()

# =============================================================
# LIMPEZA PERIÓDICA (THREAD)
# =============================================================
def periodic_cleanup():
    while True:
        time.sleep(1800)
        with manager.lock:
            now = time.time()
            to_remove = []
            for code, ticket in manager.tickets.items():
                if now - ticket.timestamp > 43200:
                    to_remove.append(code)
            for code in to_remove:
                if code in manager.reception_priority_queue:
                    manager.reception_priority_queue.remove(code)
                if code in manager.reception_normal_queue:
                    manager.reception_normal_queue.remove(code)
                if code in manager.scheduled_priority_queue:
                    manager.scheduled_priority_queue.remove(code)
                if code in manager.scheduled_normal_queue:
                    manager.scheduled_normal_queue.remove(code)
                del manager.tickets[code]
            if to_remove:
                gc.collect()
                logger.info(f"Limpeza: {len(to_remove)} tickets antigos removidos")

cleanup_thread = threading.Thread(target=periodic_cleanup, daemon=True)
cleanup_thread.start()

# =============================================================
# VERIFICAÇÃO DE ATUALIZAÇÕES (THREAD)
# =============================================================
update_info = {
    "available": False,
    "latest_version": "",
    "download_url": "",
    "current_version": DEV_INFO["versao"],
    "last_check": None
}
update_lock = threading.Lock()

def check_for_updates():
    global update_info
    try:
        # Verifica se há conexão com a internet antes de tentar
        import socket
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=3)
        except:
            with update_lock:
                update_info["available"] = False
                update_info["latest_version"] = "Sem conexão com a internet"
                update_info["last_check"] = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
            logger.info("ℹ️ Sem conexão com a internet. Pulando verificação de atualizações.")
            return False, None, None

        req = urllib.request.Request(GITHUB_API_RELEASES)
        req.add_header('Accept', 'application/json')
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode('utf-8'))
            latest_version = data.get('tag_name', '').lstrip('v')
            download_url = data.get('html_url', '')
            
            if not latest_version:
                with update_lock:
                    update_info["available"] = False
                    update_info["latest_version"] = "Nenhuma release"
                    update_info["last_check"] = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
                return False, None, None

            from packaging import version
            current_ver = version.parse(DEV_INFO["versao"])
            latest_ver = version.parse(latest_version)
            
            if latest_ver > current_ver:
                with update_lock:
                    update_info["available"] = True
                    update_info["latest_version"] = latest_version
                    update_info["download_url"] = download_url
                    update_info["last_check"] = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
                logger.info(f"🔄 Nova versão disponível: {latest_version} (atual: {DEV_INFO['versao']})")
                return True, latest_version, download_url
            else:
                with update_lock:
                    update_info["available"] = False
                    update_info["latest_version"] = latest_version
                    update_info["last_check"] = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
                logger.info(f"✅ Versão atual é a mais recente: {DEV_INFO['versao']}")
                return False, None, None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            with update_lock:
                update_info["available"] = False
                update_info["latest_version"] = "Nenhuma release publicada"
                update_info["last_check"] = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
            logger.info("ℹ️ Nenhuma release encontrada no GitHub.")
            return False, None, None
        else:
            logger.warning(f"Erro HTTP ao verificar atualizações: {e.code} - {e.reason}")
            with update_lock:
                update_info["available"] = False
                update_info["last_check"] = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
            return False, None, None
    except Exception as e:
        logger.warning(f"Erro ao verificar atualizações: {e}")
        with update_lock:
            update_info["available"] = False
            update_info["last_check"] = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
        return False, None, None

def update_checker_loop():
    while True:
        check_for_updates()
        time.sleep(300)

update_thread = threading.Thread(target=update_checker_loop, daemon=True)
update_thread.start()

# =============================================================
# CONFIGURAÇÃO DO FLASK
# =============================================================
def resource_path(relative_path):
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

if getattr(sys, 'frozen', False):
    template_folder = resource_path('templates')
    static_folder = resource_path('static')
    app = Flask(__name__, template_folder=template_folder, static_folder=static_folder)
else:
    app = Flask(__name__)

app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
app.config['JSON_AS_ASCII'] = False
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

# CORS
CORS(app, origins=[
    'http://localhost:5000',
    'http://localhost:5001',
    f'http://{get_local_ip()}:5000',
    f'http://{get_local_ip()}:5001',
])

# Rate Limiting
limiter = Limiter(key_func=get_remote_address, default_limits=["5000 per day", "1000 per hour"], storage_uri="memory://")
limiter.init_app(app)

# Token decorator
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.headers.get('Authorization')
        if not auth or not auth.startswith('Bearer '):
            logger.warning(f"Tentativa sem token de {request.remote_addr}")
            return jsonify({"error": "Token não fornecido"}), 401
        token = auth.split(' ')[1]
        if token != SECRET_TOKEN:
            logger.warning(f"Token inválido de {request.remote_addr}")
            return jsonify({"error": "Token inválido"}), 403
        return f(*args, **kwargs)
    return decorated

# =============================================================
# PLACEHOLDER DAS IMAGENS (STATIC)
# =============================================================
_font_cache = None
def get_font():
    global _font_cache
    if _font_cache is None:
        try:
            _font_cache = ImageFont.truetype("arial.ttf", 20)
        except:
            _font_cache = ImageFont.load_default()
    return _font_cache

def create_placeholder_image(filename, text, color):
    static_dir = resource_path('static')
    if not os.path.exists(static_dir):
        os.makedirs(static_dir)
    img = Image.new('RGB', (200, 100), color=color)
    draw = ImageDraw.Draw(img)
    font = get_font()
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    draw.text(((200 - w) // 2, (100 - h) // 2), text, fill="white", font=font)
    img.save(os.path.join(static_dir, filename))

static_dir = resource_path('static')
if not os.path.exists(static_dir):
    os.makedirs(static_dir)
if not os.path.exists(os.path.join(static_dir, 'icone.png')):
    create_placeholder_image('icone.png', 'Logo 1', (70, 130, 180))
if not os.path.exists(os.path.join(static_dir, 'icone.png')):
    create_placeholder_image('icone.png', 'Logo 2', (180, 130, 70))

# =============================================================
# ROTAS DO FLASK
# =============================================================
@app.route('/')
@app.route('/monitor')
def monitor():
    return render_template('monitor.html', dev_info=DEV_INFO)

@app.route('/api/status')
@limiter.exempt
def api_status():
    return jsonify(manager.get_status())

@app.route('/api/history')
@token_required
@limiter.exempt
def api_history():
    days = request.args.get('days', 10, type=int)
    calls = get_recent_calls(days)
    return jsonify({
        'total': len(calls),
        'days': days,
        'calls': calls
    })

@app.route('/api/tickets', methods=['GET'])
@limiter.exempt
def api_get_tickets():
    return jsonify(manager.get_pending_tickets())

@app.route('/health')
@limiter.exempt
def health():
    return jsonify({
        "status": "ok",
        "uptime": manager.get_status().get('uptime_seconds', 0),
        "pending": manager.get_status().get('queue_length', 0),
        "calls": manager.get_status().get('call_counter', 0)
    })

@app.after_request
def add_security_headers(response):
    if response.content_type and 'application/json' in response.content_type:
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if request.path.startswith('/api') or request.path.startswith('/atendimento') or request.path.startswith('/emissor') or request.path.startswith('/monitor'):
        response.headers['Cache-Control'] = 'no-cache'
        response.headers.pop('Pragma', None)
        response.headers.pop('Expires', None)
    return response

@app.route('/api/print', methods=['POST'])
@token_required
@limiter.limit("30 per minute")
def api_print():
    data = request.get_json() or {}
    ticket = data.get('ticket')
    name = data.get('name')
    queue_type = data.get('queue_type', 'reception')
    
    if not ticket:
        return jsonify({"error": "Ticket não informado"}), 400

    if os.environ.get('TEST_MODE') == 'true':
        try:
            remote_url = "http://10.198.130.52:5000/api/print"
            headers = {
                'Authorization': request.headers.get('Authorization'),
                'Content-Type': 'application/json'
            }
            
            logger.info(f"🔀 Encaminhando impressão para {remote_url} - Ticket: {ticket}")
            
            response = requests.post(
                remote_url,
                json={"ticket": ticket, "name": name, "queue_type": queue_type},
                headers=headers,
                timeout=10
            )
            
            # Log da resposta
            logger.info(f"📦 Resposta do servidor remoto: status={response.status_code}, body={response.text}")
            
            return jsonify(response.json()), response.status_code
        except requests.exceptions.ConnectionError as e:
            logger.error(f"❌ Erro de conexão com o servidor remoto: {e}")
            return jsonify({"error": f"Falha ao conectar ao servidor remoto: {e}"}), 503
        except requests.exceptions.Timeout:
            logger.error("❌ Timeout ao aguardar resposta do servidor remoto")
            return jsonify({"error": "Timeout ao aguardar resposta do servidor remoto"}), 504
        except Exception as e:
            logger.error(f"❌ Erro inesperado no proxy: {e}")
            return jsonify({"error": f"Erro interno no proxy: {e}"}), 500

    # Caso contrário, imprime localmente
    success, message = print_ticket_usb(ticket, name, queue_type)
    if success:
        logger.info(f"Impressão enviada: {ticket} - {message}")
        return jsonify({"success": True, "message": message})
    else:
        logger.error(f"Falha na impressão: {ticket} - {message}")
        return jsonify({"error": message}), 500

@app.route('/api/ticket', methods=['POST'])
@token_required
@limiter.limit("10 per minute")
def api_ticket():
    data = request.get_json() or {}
    code = data.get('code')
    priority = data.get('priority', False)
    name = data.get('name')
    queue_type = data.get('queue_type', 'reception')

    if code is None or str(code).strip() == '':
        code = None
    else:
        code = str(code).strip()
    if name is None or str(name).strip() == '':
        name = None
    else:
        name = str(name).strip()

    ticket_code, error = manager.emit_ticket(code, priority, name, queue_type)
    if error:
        logger.warning(f"Falha na emissão: {error} - IP {request.remote_addr}")
        return jsonify({"error": error}), 400
    logger.info(f"Senha emitida via API: {ticket_code} (fila: {queue_type}) - IP {request.remote_addr}")
    return jsonify({"ticket": ticket_code, "name": name, "queue": queue_type})

@app.route('/api/multi-ticket', methods=['POST'])
@token_required
@limiter.limit("5 per minute")
def api_multi_ticket():
    data = request.get_json() or {}
    quantity = data.get('quantity', 1)
    priority = data.get('priority', False)
    queue_type = data.get('queue_type', 'reception')

    if not isinstance(quantity, int) or quantity < 1 or quantity > 50:
        return jsonify({"error": "Quantidade inválida (1 a 50)"}), 400

    tickets = manager.emit_multiple_tickets(quantity, priority, queue_type)
    logger.info(f"Lote emitido: {len(tickets)} senhas (fila: {queue_type}) - IP {request.remote_addr}")
    return jsonify({"tickets": tickets})

@app.route('/api/next', methods=['POST'])
@token_required
@limiter.limit("20 per minute")
def api_next():
    data = request.get_json() or {}
    guiche = data.get('guiche', '')
    atendente_tipo = data.get('atendente_tipo', 'reception')

    ticket_code, name, remaining = manager.call_next(guiche, atendente_tipo)
    if ticket_code is None:
        if remaining > 0:
            return jsonify({"error": f"Aguarde {remaining:.1f} segundos", "remaining": remaining}), 429
        return jsonify({"error": "Fila vazia"}), 404
    logger.info(f"Próxima senha chamada: {ticket_code} - {guiche} (fila: {atendente_tipo}) - IP {request.remote_addr}")
    return jsonify({"ticket": ticket_code, "name": name, "guiche": guiche})

@app.route('/api/repeat', methods=['POST'])
@token_required
@limiter.limit("10 per minute")
def api_repeat():
    data = request.get_json() or {}
    guiche = data.get('guiche', '')
    atendente_tipo = data.get('atendente_tipo', 'reception')

    ticket_code, name, remaining = manager.repeat_last(guiche, atendente_tipo)
    if ticket_code is None:
        if isinstance(remaining, (int, float)) and remaining > 0:
            return jsonify({"error": f"Aguarde {remaining:.1f} segundos", "remaining": remaining}), 429
        return jsonify({"error": "Nenhuma senha para repetir"}), 400
    logger.info(f"Última senha repetida: {ticket_code} - {guiche} (fila: {atendente_tipo}) - IP {request.remote_addr}")
    return jsonify({"ticket": ticket_code, "name": name, "guiche": guiche})

@app.route('/api/call-specific', methods=['POST'])
@token_required
@limiter.limit("10 per minute")
def api_call_specific():
    data = request.get_json() or {}
    code = data.get('code', '').strip()
    guiche = data.get('guiche', '')
    atendente_tipo = data.get('atendente_tipo', 'reception')

    if not code:
        return jsonify({"error": "Código não informado"}), 400

    ticket_code, name, remaining = manager.call_specific(code, guiche, atendente_tipo)
    if ticket_code is None:
        if isinstance(remaining, (int, float)) and remaining > 0:
            return jsonify({"error": f"Aguarde {remaining:.1f} segundos", "remaining": remaining}), 429
        return jsonify({"error": "Senha inválida"}), 400
    logger.info(f"Chamada específica: {ticket_code} - {guiche} (fila: {atendente_tipo}) - IP {request.remote_addr}")
    return jsonify({"ticket": ticket_code, "name": name, "guiche": guiche})

@app.route('/api/ticket/<code>', methods=['PUT'])
@token_required
@limiter.limit("20 per minute")
def api_update_ticket(code):
    data = request.get_json() or {}
    priority = data.get('priority', False)
    success, error = manager.update_ticket_priority(code, priority)
    if not success:
        return jsonify({"error": error}), 400
    logger.info(f"Prioridade da senha {code} alterada para {priority} - IP {request.remote_addr}")
    return jsonify({"success": True})

@app.route('/api/ticket/<code>', methods=['DELETE'])
@token_required
@limiter.limit("10 per minute")
def api_delete_ticket(code):
    success, error = manager.delete_ticket(code)
    if not success:
        return jsonify({"error": error}), 400
    logger.info(f"Senha {code} excluída - IP {request.remote_addr}")
    return jsonify({"success": True})

@app.route('/atendimento')
def atendimento():
    return render_template('atendimento.html', dev_info=DEV_INFO)

@app.route('/emissor')
def emissor():
    return render_template('emissor.html', dev_info=DEV_INFO)

@app.route('/api/ticket/<code>/edit', methods=['PUT'])
@token_required
@limiter.limit("20 per minute")
def api_edit_ticket(code):
    """Edita nome e fila de uma senha pendente"""
    data = request.get_json() or {}
    name = data.get('name')
    queue_type = data.get('queue_type')  # 'reception' ou 'scheduled'

    # Verifica se a senha existe
    with manager.lock:
        if code not in manager.tickets:
            return jsonify({"error": "Senha não encontrada"}), 404

        ticket = manager.tickets[code]

        # Atualiza nome (se fornecido)
        if name is not None:
            name_clean = name.strip()[:50] if name else None
            name_clean = ''.join(c for c in name_clean if c.isprintable() and c not in '<>') if name_clean else None
            ticket.name = name_clean

        # Atualiza fila (se fornecido e diferente)
        if queue_type is not None:
            if queue_type not in ['reception', 'scheduled']:
                return jsonify({"error": "Fila inválida. Use 'reception' ou 'scheduled'"}), 400

            old_queue = ticket.queue_type
            if old_queue != queue_type:
                # Remove da fila antiga
                if old_queue == 'reception':
                    if ticket.priority:
                        manager.reception_priority_queue.remove(code)
                    else:
                        manager.reception_normal_queue.remove(code)
                else:  # scheduled
                    if ticket.priority:
                        manager.scheduled_priority_queue.remove(code)
                    else:
                        manager.scheduled_normal_queue.remove(code)

                # Adiciona na nova fila
                ticket.queue_type = queue_type
                if queue_type == 'reception':
                    if ticket.priority:
                        manager.reception_priority_queue.append(code)
                    else:
                        manager.reception_normal_queue.append(code)
                else:  # scheduled
                    if ticket.priority:
                        manager.scheduled_priority_queue.append(code)
                    else:
                        manager.scheduled_normal_queue.append(code)

        logger.info(f"Senha {code} editada (nome: {ticket.name}, fila: {ticket.queue_type}) - IP {request.remote_addr}")
        return jsonify({"success": True, "ticket": code, "name": ticket.name, "queue_type": ticket.queue_type})

# =============================================================
# INTERFACE PYQT5 - VERSÃO 1.0.1 COM DUAS COLUNAS E LISTA DE EVENTOS
# =============================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"SERVIDOR CASA CAI v{DEV_INFO['versao']}")
        self.setMinimumSize(1000, 600)
        self.resize(1200, 700)
        self.setWindowIcon(QIcon(resource_path('static/icone.ico') if os.path.exists(resource_path('static/icone.ico')) else None))
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)
        
        # ========================
        # CABEÇALHO (logo2 | icone + título | logo1)
        # ========================
        header = QHBoxLayout()
        
        # Logo esquerda (logo2.png)
        logo_left = QLabel()
        logo_left_path = resource_path('static/logo2.png')
        if os.path.exists(logo_left_path):
            pixmap = QPixmap(logo_left_path)
            if not pixmap.isNull():
                pixmap = pixmap.scaledToHeight(60, Qt.SmoothTransformation)
                logo_left.setPixmap(pixmap)
        logo_left.setFixedHeight(60)
        header.addWidget(logo_left)
        
        # Espaço flexível entre esquerda e centro
        header.addStretch()
        
        # Widget central (icone + título)
        center_widget = QWidget()
        center_layout = QHBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(10)
        
        # Ícone central (icone.png)
        icon_label = QLabel()
        icon_path = resource_path('static/icone.png')
        if os.path.exists(icon_path):
            pixmap = QPixmap(icon_path)
            if not pixmap.isNull():
                pixmap = pixmap.scaledToHeight(60, Qt.SmoothTransformation)
                icon_label.setPixmap(pixmap)
        icon_label.setFixedHeight(60)
        center_layout.addWidget(icon_label)
        
        # Título
        title = QLabel("CASA DE ASSISTÊNCIA INTEGRADA (CAI)")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))
        title.setStyleSheet("color: #2c3e50;")
        center_layout.addWidget(title)
        
        header.addWidget(center_widget)
        
        # Espaço flexível entre centro e direita
        header.addStretch()
        
        # Logo direita (logo1.png)
        logo_right = QLabel()
        logo_right_path = resource_path('static/logo1.png')
        if os.path.exists(logo_right_path):
            pixmap = QPixmap(logo_right_path)
            if not pixmap.isNull():
                pixmap = pixmap.scaledToHeight(60, Qt.SmoothTransformation)
                logo_right.setPixmap(pixmap)
        logo_right.setFixedHeight(60)
        header.addWidget(logo_right)
        
        main_layout.addLayout(header)
        
        # Linha fina
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        main_layout.addWidget(line)
        
        # ========================
        # CORPO: DUAS COLUNAS (informações à esquerda, lista à direita)
        # ========================
        splitter = QSplitter(Qt.Horizontal)
        
        # ======= COLUNA ESQUERDA: INFORMAÇÕES =======
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(5, 5, 5, 5)
        left_layout.setSpacing(8)
        
        # Título "INFORMAÇÕES DE ACESSO"
        title_info = QLabel("INFORMAÇÕES DE ACESSO")
        title_info.setFont(QFont("Segoe UI", 12, QFont.Bold))
        title_info.setStyleSheet("color: #2c3e50;")
        left_layout.addWidget(title_info)
        
        # Frame com as informações
        info_frame = QFrame()
        info_frame.setStyleSheet("background-color: #f8f9fa; border-radius: 8px; padding: 10px;")
        form_layout = QFormLayout(info_frame)
        form_layout.setSpacing(4)
        form_layout.setLabelAlignment(Qt.AlignRight)
        form_layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        
        # Computador
        comp_label = QLabel(socket.gethostname())
        comp_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        form_layout.addRow("💻 Computador:", comp_label)
        
        # IP + Porta
        local_ip = get_local_ip()
        ip_label = QLabel(f"{local_ip}:5000")
        ip_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        form_layout.addRow("🌐 IP:", ip_label)
        
        # Token
        token_label = QLabel(SECRET_TOKEN)
        token_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        token_label.setStyleSheet("color: #e67e22; font-weight: bold;")
        form_layout.addRow("🔑 Token:", token_label)
        
        # URLs (agrupadas)
        urls_text = (
            f"📺 Monitor (público):\n    http://{local_ip}:5000/monitor\n\n"
            f"💼 Atendente (protegido):\n    http://{local_ip}:5000/atendimento\n\n"
            f"🎫 Emissor (protegido):\n    http://{local_ip}:5000/emissor"
        )
        urls_label = QLabel(urls_text)
        urls_label.setFont(QFont("Segoe UI", 10))
        urls_label.setStyleSheet("color: #2c3e50; background-color: #ecf0f1; border-radius: 5px; padding: 5px;")
        urls_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        form_layout.addRow("🔗 URLs:", urls_label)
        
        # Status
        self.status_label = QLabel("Iniciando...")
        self.status_label.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.status_label.setStyleSheet("color: #2c3e50;")
        form_layout.addRow("📊 Status:", self.status_label)
        
        # Última verificação
        self.last_update_label = QLabel("---")
        self.last_update_label.setFont(QFont("Segoe UI", 10))
        self.last_update_label.setStyleSheet("color: #7f8c8d;")
        form_layout.addRow("🔄 Verificação:", self.last_update_label)
        
        # Impressora
        printer_name = get_printer_name() if HAS_WIN32PRINT else None
        printer_label = QLabel(printer_name if printer_name else "Nenhuma detectada")
        printer_label.setFont(QFont("Segoe UI", 10))
        printer_label.setStyleSheet("color: #7f8c8d;")
        printer_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        form_layout.addRow("🖨️ Impressora:", printer_label)
        
        left_layout.addWidget(info_frame)
        left_layout.addStretch()
        
        # ======= COLUNA DIREITA: LISTA DE EVENTOS =======
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(5, 5, 5, 5)
        right_layout.setSpacing(8)
        
        # Título da lista
        title_events = QLabel("📋 EVENTOS EM TEMPO REAL")
        title_events.setFont(QFont("Segoe UI", 12, QFont.Bold))
        title_events.setStyleSheet("color: #2c3e50;")
        right_layout.addWidget(title_events)
        
        # Lista de eventos
        self.event_list = QListWidget()
        self.event_list.setFont(QFont("Segoe UI", 10))
        self.event_list.setStyleSheet("""
            QListWidget { 
                background-color: #ffffff; 
                border: 1px solid #ddd; 
                border-radius: 5px;
                padding: 5px;
            }
            QListWidget::item {
                padding: 4px;
                border-bottom: 1px solid #eee;
            }
            QListWidget::item:selected {
                background-color: #2c3e50;
                color: #ffffff;
            }
            QListWidget::item:selected:!active {
                background-color: #34495e;
                color: #ffffff;
            }
        """)
        right_layout.addWidget(self.event_list)
        
        # Controles da lista
        btn_clear_events = QPushButton("🗑️ Limpar Lista")
        btn_clear_events.clicked.connect(self.clear_event_list)
        btn_clear_events.setFont(QFont("Segoe UI", 9))
        btn_clear_events.setStyleSheet("padding: 5px 15px; background-color: #e74c3c; color: white; border: none; border-radius: 4px;")
        right_layout.addWidget(btn_clear_events, alignment=Qt.AlignRight)
        
        # ======= ADICIONAR AS COLUNAS AO SPLITTER =======
        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setSizes([450, 550])
        main_layout.addWidget(splitter)
        
        # ========================
        # BOTÕES (inferior direito)
        # ========================
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        self.info_btn = QPushButton("📄 Informações do Sistema")
        self.info_btn.clicked.connect(self.show_file_info)
        self.info_btn.setFont(QFont("Segoe UI", 10))
        self.info_btn.setStyleSheet("padding: 8px 18px; font-weight: bold; background-color: #3498db; color: white; border: none; border-radius: 6px;")
        btn_layout.addWidget(self.info_btn)
        
        self.update_btn = QPushButton("🔄 Procurar por Atualizações")
        self.update_btn.clicked.connect(self.manual_update_check)
        self.update_btn.setFont(QFont("Segoe UI", 10))
        self.update_btn.setStyleSheet("padding: 8px 18px; font-weight: bold; background-color: #e67e22; color: white; border: none; border-radius: 6px;")
        btn_layout.addWidget(self.update_btn)
        
        main_layout.addLayout(btn_layout)
        
        # ========================
        # TIMERS E ATUALIZAÇÕES
        # ========================
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self.update_status)
        self.status_timer.start(5000)
        self.update_status()
        
        self.event_timer = QTimer()
        self.event_timer.timeout.connect(self.update_event_list)
        self.event_timer.start(1000)
        
        QTimer.singleShot(3000, self.auto_update_check)
    
    def update_status(self):
        try:
            status = manager.get_status()
            queue_len = status.get('queue_length', 0)
            calls = status.get('call_counter', 0)
            self.status_label.setText(f"{queue_len} senhas aguardando | {calls} chamadas realizadas")
        except Exception as e:
            self.status_label.setText("Erro ao obter informações")
            logger.error(f"Erro ao atualizar status na interface: {e}")
        
        with update_lock:
            if update_info["last_check"]:
                self.last_update_label.setText(update_info["last_check"])
    
    def update_event_list(self):
        """Atualiza a lista de eventos com formato: [dd/mm hh:mm] Código - Nome (Fila)"""
        with event_queue_lock:
            while event_queue:
                event = event_queue.popleft()
                # Monta o texto
                nome = f" - {event['name']}" if event.get('name') else ""
                item_text = f"[{event['date']} {event['time']}] {event['ticket']}{nome} ({event['details']})"
                item = QListWidgetItem(item_text)
                
                # Define a cor de fundo com base na fila
                queue_type = event.get('queue_type', '')
                if queue_type == 'reception':
                    item.setBackground(QColor(200, 220, 255))  # Azul claro
                elif queue_type == 'scheduled':
                    item.setBackground(QColor(255, 220, 180))  # Laranja claro
                else:
                    item.setBackground(QColor(240, 240, 240))  # Neutro
                
                item.setForeground(QColor(0, 0, 0))
                
                self.event_list.addItem(item)
                self.event_list.scrollToBottom()
        
        # Limitar a lista a 100 itens
        while self.event_list.count() > 100:
            self.event_list.takeItem(0)
    
    def clear_event_list(self):
        self.event_list.clear()
    
    def show_file_info(self):
        msg = QMessageBox()
        msg.setWindowTitle("Informações do Sistema")
        msg.setIcon(QMessageBox.Information)
        info_text = (
            f"<b>Versão:</b><br> {DEV_INFO['versao']}<br><br>"
            f"<b>Data da Versão:</b><br> {DEV_INFO['data_versao']}<br><br>"
            f"<b>Descrição:</b><br> {DEV_INFO['descricao']}<br><br>"
            f"<b>Órgão Responsável:</b><br> {DEV_INFO['orgao_responsavel']}<br><br>"
            f"<b>Chefe da Vigilância Socioassistencial:</b><br> {DEV_INFO['chefe_vigilancia']}<br><br>"
            f"<b>Desenvolvimento e Programação:</b><br> {DEV_INFO['desenvolvimento']}<br><br>"
            f"<b>Colaboradores / Agradecimentos:</b><br> {DEV_INFO['colaboradores']}<br><br>"
            f"<b>Ano:</b><br> {DEV_INFO['ano']}"
        )
        msg.setText(info_text)
        msg.setMinimumSize(550, 450)
        msg.exec_()
    
    def auto_update_check(self):
        self.update_btn.setEnabled(False)
        self.update_btn.setText("⏳ Verificando...")
        try:
            available, version, url = check_for_updates()
            if available:
                self.show_update_available(version, url)
            else:
                QMessageBox.information(self, "Atualizações", "✅ Você está usando a versão mais recente.")
        except Exception as e:
            QMessageBox.warning(self, "Erro", f"Falha ao verificar atualizações: {str(e)}")
        finally:
            self.update_btn.setEnabled(True)
            self.update_btn.setText("🔄 Procurar por Atualizações")
    
    def manual_update_check(self):
        self.update_btn.setEnabled(False)
        self.update_btn.setText("⏳ Verificando...")
        try:
            available, version, url = check_for_updates()
            if available:
                self.show_update_available(version, url)
            else:
                QMessageBox.information(self, "Atualizações", "✅ Você está usando a versão mais recente.")
        except Exception as e:
            QMessageBox.warning(self, "Erro", f"Falha ao verificar atualizações: {str(e)}")
        finally:
            self.update_btn.setEnabled(True)
            self.update_btn.setText("🔄 Procurar por Atualizações")
    
    def show_update_available(self, version, url):
        msg = QMessageBox()
        msg.setWindowTitle("Atualização Disponível")
        msg.setIcon(QMessageBox.Information)
        msg.setText(
            f"🔄 Nova versão disponível!\n\n"
            f"Versão atual: {DEV_INFO['versao']}\n"
            f"Nova versão: {version}\n\n"
            f"Deseja baixar a atualização?"
        )
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.Yes)
        if msg.exec_() == QMessageBox.Yes:
            import webbrowser
            webbrowser.open(url)

# =============================================================
# FUNÇÃO PARA RODAR FLASK EM THREAD SEPARADA
# =============================================================
def run_flask():
    try:
        from waitress import serve
        serve(app, host='0.0.0.0', port=5000, threads=4)
    except ImportError:
        app.run(host='0.0.0.0', port=5000, debug=False, threaded=True, use_reloader=False)

# =============================================================
# PONTO DE ENTRADA PRINCIPAL
# =============================================================
if __name__ == '__main__':
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    
    qt_app = QApplication(sys.argv)
    qt_app.setStyle('Fusion')
    
    window = MainWindow()
    window.show()
    
    local_ip = get_local_ip()
    print("=" * 100)
    print("🏥 SERVIDOR CASA CAI (Duas Filas - RC/RP/AN/AP)")
    print("=" * 100)
    print(f"📅 Início: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    print(f"💻 Nome do computador: {socket.gethostname()}")
    print(f"🌐 IP Local: {local_ip}")
    print("=" * 100)
    print("\n📱 ACESSO:")
    print(f"   📺 Monitor (público):    http://{local_ip}:5000/monitor")
    print(f"   💼 Atendente (protegido): http://{local_ip}:5000/atendimento")
    print(f"   🎫 Emissor (protegido):   http://{local_ip}:5000/emissor")
    print("=" * 100)
    if HAS_WIN32PRINT:
        printer = get_printer_name()
        if printer:
            print(f"🖨️ Impressora detectada: {printer}")
        else:
            print("⚠️ Nenhuma impressora USB detectada")
    print("=" * 100)
    print("✅ Servidor rodando na porta 5000")
    print("✅ Interface gráfica iniciada.")
    print(f"📋 Versão atual: {DEV_INFO['versao']}")
    
    sys.exit(qt_app.exec_())