import os
import sys
import time
import threading
import logging
import gc
import socket
import csv
from functools import wraps
from logging.handlers import RotatingFileHandler
from collections import deque
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_cors import CORS
from PIL import Image, ImageDraw, ImageFont

# ------------------------------------------------------------
# IMPRESSÃO USB
# ------------------------------------------------------------
try:
    import win32print
    HAS_WIN32PRINT = True
except ImportError:
    HAS_WIN32PRINT = False
    print("⚠️ win32print não disponível. Impressão USB não funcionará.")

def get_printer_name():
    """Obtém o nome da impressora USB conectada"""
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
    """Imprime um recibo no formato EXATO do emissor-copia.html com corte"""
    if not HAS_WIN32PRINT:
        return False, "win32print não disponível"
    
    try:
        printer_name = get_printer_name()
        if not printer_name:
            return False, "Nenhuma impressora encontrada"

        now = datetime.now().strftime('%d/%m/%Y, %H:%M:%S')
        
        # ============================================================
        # FORMATO EXATO DO EMISSOR-COPIA.HTML
        # ============================================================
        data = bytearray()
        
        # 1. Inicializa a impressora
        data.extend(b'\x1B\x40')
        
        # 2. Centraliza
        data.extend(b'\x1B\x61\x01')
        
        # 3. Linha em branco no topo
        data.extend(b'\n')
        
        # 4. Título "CASA CAI" (fonte ampliada - igual ao HTML)
        data.extend(b'\x1D\x21\x10')  # Fonte dupla altura + largura
        data.extend("CASA CAI\n".encode('cp850', errors='replace'))
        data.extend(b'\x1D\x21\x00')  # Fonte normal
        
        # 5. Linha separadora (igual ao HTML)
        data.extend(("=" * 40 + "\n").encode('cp850', errors='replace'))
        data.extend(b'\n')
        
        # 6. "SENHA" (igual ao HTML)
        data.extend("SENHA\n".encode('cp850', errors='replace'))
        data.extend(b'\n')
        
        # 7. Número da senha (fonte 2x - igual ao HTML que usa 28pt)
        data.extend(b'\x1D\x21\x30')  # Fonte 2x altura + 2x largura
        data.extend((ticket + "\n").encode('cp850', errors='replace'))
        data.extend(b'\x1D\x21\x00')  # Fonte normal
        data.extend(b'\n')
        
        # 8. Linha separadora
        data.extend(("=" * 40 + "\n").encode('cp850', errors='replace'))
        data.extend(b'\n')
        
        # 9. Data (igual ao HTML)
        data.extend(("Data: " + now + "\n").encode('cp850', errors='replace'))
        data.extend(b'\n')
        
        # 10. Linha separadora
        data.extend(("=" * 40 + "\n").encode('cp850', errors='replace'))
        data.extend(b'\n')
        
        # 11. Rodapé (igual ao HTML)
        data.extend("AGUARDE NO PAINEL\n".encode('cp850', errors='replace'))
        data.extend(b'\n')
        data.extend(b'\n')
        
        # ============================================================
        # COMANDOS DE CORTE (MÚLTIPLOS PARA GARANTIR)
        # ============================================================
        data.extend(b'\x1D\x56\x42\x00')  # Corte parcial (Epson)
        data.extend(b'\x1D\x56\x41\x00')  # Corte total (Epson)
        data.extend(b'\x1B\x69')          # Corte genérico
        data.extend(b'\x1B\x64\x02')      # Corte Star
        data.extend(b'\n' * 5)            # Avança papel
        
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

# ------------------------------------------------------------
# GERENCIAMENTO DO TOKEN DE SEGURANÇA
# ------------------------------------------------------------
TOKEN_FILE = 'token.conf'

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

# ------------------------------------------------------------
# CONFIGURAÇÃO DE LOG COM ROTAÇÃO
# ------------------------------------------------------------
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

# ------------------------------------------------------------
# ARMAZENAMENTO EM CSV
# ------------------------------------------------------------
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
    """Salva um atendimento no arquivo CSV"""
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
    """Retorna todos os atendimentos dos últimos N dias"""
    try:
        init_csv()
        if not os.path.exists(CSV_FILE):
            return []
        
        cutoff = datetime.now() - timedelta(days=days)
        recent_calls = []
        
        with open(CSV_FILE, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            header = next(reader, None)  # Pula cabeçalho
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

# ------------------------------------------------------------
# FUNÇÃO PARA OBTER IP DA MÁQUINA
# ------------------------------------------------------------
def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

# ------------------------------------------------------------
# CONFIGURAÇÃO PARA EMPACOTAMENTO
# ------------------------------------------------------------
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

# ------------------------------------------------------------
# SEGURANÇA: CORS, RATE LIMITING, TOKEN
# ------------------------------------------------------------
CORS(app, origins=[
    'http://localhost:5000',
    'http://localhost:5001',
    f'http://{get_local_ip()}:5000',
    f'http://{get_local_ip()}:5001',
])

limiter = Limiter(key_func=get_remote_address, default_limits=["5000 per day", "1000 per hour"], storage_uri="memory://")
limiter.init_app(app)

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

# ------------------------------------------------------------
# CONFIGURAÇÕES
# ------------------------------------------------------------
MAX_PENDING_TICKETS = 300
MAX_HISTORY_SIZE = 100
CALL_COOLDOWN = 2

DEV_INFO = {
    "versao": "1.0.0",
    "data_versao": "Junho/2026",
    "descricao": "Gestão de atendimento e emissão de senhas. CASA CAI",
    "orgao_responsavel": "Secretaria Municipal de Desenvolvimento e Assistência Social (SEDEAS)",
    "chefe_vigilancia": "Rafael Garcia Morcillo Junior",
    "desenvolvimento": "Nelson Carvalho - nelson77carvalho@gmail.com",
    "colaboradores": "À toda equipe SEDEAS e Casa CAI",
    "ano": "2026"
}

_font_cache = None
def get_font():
    global _font_cache
    if _font_cache is None:
        try:
            _font_cache = ImageFont.truetype("arial.ttf", 20)
        except:
            _font_cache = ImageFont.load_default()
    return _font_cache

# ------------------------------------------------------------
# GERENCIADOR DE SENHAS COM DUAS FILAS
# ------------------------------------------------------------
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

            # Salva no CSV
            save_call_to_csv(next_code, name, atendente_tipo, guiche, 'chamada')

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

            # Salva no CSV como repetição
            save_call_to_csv(last['code'], last['name'], atendente_tipo, self.last_guiche, 'repeticao')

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

            # Salva no CSV
            save_call_to_csv(next_code, name, atendente_tipo, guiche, 'especifica')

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

# ------------------------------------------------------------
# LIMPEZA PERIÓDICA
# ------------------------------------------------------------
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

# ------------------------------------------------------------
# PLACEHOLDER DAS IMAGENS
# ------------------------------------------------------------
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
if not os.path.exists(os.path.join(static_dir, 'logo1.png')):
    create_placeholder_image('logo1.png', 'Logo 1', (70, 130, 180))
if not os.path.exists(os.path.join(static_dir, 'logo2.png')):
    create_placeholder_image('logo2.png', 'Logo 2', (180, 130, 70))

# ------------------------------------------------------------
# ROTAS
# ------------------------------------------------------------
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
    """Retorna o histórico completo dos últimos 10 dias"""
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

# ------------------------------------------------------------
# EXECUÇÃO
# ------------------------------------------------------------
if __name__ == '__main__':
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
    
    try:
        from waitress import serve
        serve(app, host='0.0.0.0', port=5000, threads=4)
    except ImportError:
        app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)