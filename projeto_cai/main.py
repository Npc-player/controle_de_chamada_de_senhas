import sys
import json
import threading
from datetime import datetime
import os
import re
import time

import requests
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle, Rectangle
from kivy.logger import Logger
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.popup import Popup
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.image import Image
from kivy.uix.textinput import TextInput
from kivy.metrics import dp, sp
from kivy.utils import platform

IS_ANDROID = platform == 'android'

HAS_BLUETOOTH = False
AndroidActivity = None
View = None
BluetoothAdapter = None
BluetoothDevice = None
UUID = None
SPP_UUID = None

if IS_ANDROID:
    try:
        from jnius import autoclass

        AndroidActivity = autoclass('org.kivy.android.PythonActivity')
        View = autoclass('android.view.View')
        BluetoothAdapter = autoclass('android.bluetooth.BluetoothAdapter')
        BluetoothDevice = autoclass('android.bluetooth.BluetoothDevice')
        UUID = autoclass('java.util.UUID')
        SPP_UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")
        HAS_BLUETOOTH = True
        Logger.info("Módulos Android carregados com sucesso.")
    except ImportError:
        Logger.warning("Pyjnius não disponível – Bluetooth não funcionará.")
    except Exception as e:
        Logger.warning(f"Erro ao carregar classes Android: {e}")
else:
    Logger.info("Executando fora do Android – Bluetooth desabilitado.")


class RoundedButton(Button):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.background_normal = ''
        self.background_down = ''
        self._original_bg_color = self.background_color
        self.background_color = (0, 0, 0, 0)
        self.bind(pos=self._update_canvas, size=self._update_canvas, state=self._update_canvas)
        self._update_canvas()

    def _update_canvas(self, *args):
        self.canvas.before.clear()
        if self.height <= 0 or self.width <= 0:
            return
        radius = min(self.height / 2, dp(40))
        with self.canvas.before:
            # Sombra com efeito 3D
            shadow_offset = dp(4) if self.state == 'down' else dp(6)
            shadow_alpha = 0.4 if self.state == 'down' else 0.3
            Color(0, 0, 0, shadow_alpha)
            RoundedRectangle(pos=(self.pos[0] + dp(2), self.pos[1] - shadow_offset),
                             size=self.size, radius=[radius])
            bg = self._original_bg_color
            if self.state == 'down':
                Color(bg[0] * 0.8, bg[1] * 0.8, bg[2] * 0.8, bg[3])
            else:
                Color(*bg)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[radius])


def set_immersive_mode():
    if IS_ANDROID and HAS_BLUETOOTH and View and AndroidActivity:
        try:
            activity = AndroidActivity.mActivity
            decor_view = activity.getWindow().getDecorView()
            decor_view.setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
            )
        except Exception as e:
            Logger.error(f"Falha no modo imersivo: {e}")


def keep_screen_on(keep=True):
    if not IS_ANDROID:
        return
    try:
        Window.keep_awake = keep
    except AttributeError:
        try:
            from jnius import autoclass
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            Context = autoclass('android.content.Context')
            PowerManager = autoclass('android.os.PowerManager')

            activity = PythonActivity.mActivity
            pm = activity.getSystemService(Context.POWER_SERVICE)
            if keep:
                wake_lock = pm.newWakeLock(
                    PowerManager.SCREEN_BRIGHT_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP,
                    'Kivy:KeepScreenOn'
                )
                wake_lock.acquire()
                App.get_running_app().wake_lock = wake_lock
            else:
                wake_lock = getattr(App.get_running_app(), 'wake_lock', None)
                if wake_lock and wake_lock.isHeld():
                    wake_lock.release()
        except Exception as e:
            Logger.warning(f"Não foi possível manter tela ligada: {e}")


class ConfigScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.build_ui()

    def build_ui(self):
        with self.canvas.before:
            Color(0.1, 0.2, 0.4, 1)
            self.bg_rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(pos=self._update_bg, size=self._update_bg)

        main_layout = BoxLayout(orientation='vertical', spacing=dp(20), padding=dp(30))

        header = BoxLayout(size_hint_y=0.12, orientation='horizontal', spacing=dp(10))
        with header.canvas.before:
            Color(0.05, 0.15, 0.3, 1)
            self.header_rect = Rectangle(size=header.size, pos=header.pos)
        header.bind(pos=self._update_header_rect, size=self._update_header_rect)

        logo_left_path = 'static/logo2.png'
        if os.path.exists(logo_left_path):
            logo_left = Image(source=logo_left_path, size_hint_x=0.2, keep_ratio=True)
        else:
            logo_left = Label(text='🏥', font_size=sp(30), size_hint_x=0.2, color=(1,1,1,1))

        title = Label(
            text='CONFIGURAÇÃO INICIAL',
            font_size=sp(24),
            bold=True,
            color=(1, 1, 1, 1),
            size_hint_x=0.6,
            halign='center',
            valign='middle'
        )
        title.bind(size=title.setter('text_size'))

        logo_right_path = 'static/logo1.png'
        if os.path.exists(logo_right_path):
            logo_right = Image(source=logo_right_path, size_hint_x=0.2, keep_ratio=True)
        else:
            logo_right = Label(text='📋', font_size=sp(30), size_hint_x=0.2, color=(1,1,1,1))

        header.add_widget(logo_left)
        header.add_widget(title)
        header.add_widget(logo_right)

        form = BoxLayout(orientation='vertical', spacing=dp(15), size_hint_y=0.68, padding=dp(20))

        form.add_widget(Label(text='URL do Servidor:', size_hint_y=0.08, color=(1, 1, 1, 1),
                              font_size=sp(18), halign='left', valign='middle'))
        server_box = BoxLayout(orientation='horizontal', size_hint_y=0.12, spacing=dp(5))
        prefix = Label(text='http://', size_hint_x=0.15, color=(0.9, 0.9, 0.9, 1), font_size=sp(16))
        self.server_ip = TextInput(
            hint_text='192.168.1.100:5000',
            multiline=False,
            font_size=sp(16),
            size_hint_x=0.85,
            background_color=(0.2, 0.2, 0.2, 1),
            foreground_color=(1, 1, 1, 1)
        )
        server_box.add_widget(prefix)
        server_box.add_widget(self.server_ip)
        form.add_widget(server_box)

        form.add_widget(Label(text='MAC da Impressora Bluetooth:', size_hint_y=0.08, color=(1, 1, 1, 1),
                              font_size=sp(18), halign='left', valign='middle'))
        self.mac_input = TextInput(
            hint_text='XX:XX:XX:XX:XX:XX',
            multiline=False,
            font_size=sp(16),
            size_hint_y=0.12,
            background_color=(0.2, 0.2, 0.2, 1),
            foreground_color=(1, 1, 1, 1)
        )
        form.add_widget(self.mac_input)

        form.add_widget(Label(text='Token de Segurança:', size_hint_y=0.08, color=(1, 1, 1, 1),
                            font_size=sp(18), halign='left', valign='middle'))
        self.token_input = TextInput(
            hint_text='token do servidor',
            multiline=False,
            font_size=sp(16),
            size_hint_y=0.12,
            background_color=(0.2, 0.2, 0.2, 1),
            foreground_color=(1, 1, 1, 1)
        )
        form.add_widget(self.token_input)

        btn_start = RoundedButton(
            text='🚀 FIXAR TELA',
            font_size=sp(28),
            bold=True,
            background_color=(0.05, 0.5, 0.15, 1),
            color=(1, 1, 1, 1),
            size_hint_y=0.15
        )
        btn_start.bind(on_press=self.start_kiosk)
        form.add_widget(btn_start)

        main_layout.add_widget(header)
        main_layout.add_widget(form)

        footer = BoxLayout(size_hint_y=0.06, padding=[dp(10), dp(5)])
        footer_label = Label(
            text='Configure os dados acima para iniciar o sistema',
            font_size=sp(12),
            color=(0.8, 0.9, 1, 1),
            halign='center',
            valign='middle'
        )
        footer.add_widget(footer_label)
        main_layout.add_widget(footer)

        self.add_widget(main_layout)

        app = App.get_running_app()
        if app.config_data.get('server_ip'):
            self.server_ip.text = app.config_data['server_ip']
        if app.config_data.get('printer_mac'):
            self.mac_input.text = app.config_data['printer_mac']
        if app.config_data.get('token'):
            self.token_input.text = app.config_data['token']

    def _update_bg(self, instance, value):
        self.bg_rect.pos = instance.pos
        self.bg_rect.size = instance.size

    def _update_header_rect(self, instance, value):
        self.header_rect.pos = instance.pos
        self.header_rect.size = instance.size

    def validate_mac(self, mac):
        pattern = re.compile(r'^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$')
        return pattern.match(mac) is not None

    def start_kiosk(self, instance):
        server_ip = self.server_ip.text.strip()
        if not server_ip:
            self.show_error("Endereço do servidor não pode estar vazio.")
            return
        server_url = 'http://' + server_ip

        printer_mac = self.mac_input.text.strip().upper()
        if not printer_mac:
            self.show_error("MAC da impressora não pode estar vazio.")
            return
        if not self.validate_mac(printer_mac):
            self.show_error("MAC inválido. Use o formato XX:XX:XX:XX:XX:XX")
            return

        token = self.token_input.text.strip()
        if not token:
            self.show_error("Token de segurança não pode estar vazio.")
            return

        app = App.get_running_app()
        app.config_data['server_ip'] = server_ip
        app.config_data['server_url'] = server_url
        app.config_data['printer_mac'] = printer_mac
        app.config_data['token'] = token
        app.save_config()

        set_immersive_mode()
        keep_screen_on(True)
        app.sm.current = 'main'

    def show_error(self, message):
        popup = Popup(title='Erro',
                     content=Label(text=message, font_size=sp(14)),
                     size_hint=(0.8, 0.3))
        popup.open()
        Clock.schedule_once(lambda dt: popup.dismiss(), 3)


class MainScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.current_popup = None
        self.tap_count = 0
        self.tap_timeout = None
        self.is_processing = False
        self.build_ui()

    def build_ui(self):
        with self.canvas.before:
            Color(0.1, 0.2, 0.4, 1)
            self.bg_rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(pos=self._update_bg, size=self._update_bg)

        main_layout = BoxLayout(orientation='vertical', spacing=0)

        # ========== CABEÇALHO ==========
        header = BoxLayout(
            size_hint_y=0.12,
            orientation='horizontal',
            padding=[dp(10), dp(5)],
            spacing=dp(5)
        )
        with header.canvas.before:
            Color(0.05, 0.15, 0.3, 1)
            self.header_rect = Rectangle(size=header.size, pos=header.pos)
        header.bind(pos=self._update_header_rect, size=self._update_header_rect)

        logo_left_path = 'static/logo2.png'
        if os.path.exists(logo_left_path):
            logo_left = Image(source=logo_left_path, size_hint_x=0.2, keep_ratio=True)
        else:
            logo_left = Label(text='🏥', font_size=sp(24), size_hint_x=0.2, color=(1,1,1,1))

        title = Label(
            text='CASA DE ASSISTÊNCIA INTEGRADA (CAI)',
            font_size=sp(20),
            bold=True,
            color=(1, 1, 1, 1),
            size_hint_x=0.6,
            halign='center',
            valign='middle',
            text_size=(None, None)
        )
        title.bind(size=self._update_title_text_size)
        title.bind(on_touch_down=self.on_title_touch)

        logo_right_path = 'static/logo1.png'
        if os.path.exists(logo_right_path):
            logo_right = Image(source=logo_right_path, size_hint_x=0.2, keep_ratio=True)
        else:
            logo_right = Label(text='📋', font_size=sp(24), size_hint_x=0.2, color=(1,1,1,1))

        header.add_widget(logo_left)
        header.add_widget(title)
        header.add_widget(logo_right)
        main_layout.add_widget(header)

        # ========== CONTEÚDO ÚNICO (RECEPÇÃO) ==========
        content = BoxLayout(
            orientation='vertical',
            padding=[dp(30), dp(20)],
            spacing=dp(20),
            size_hint_y=0.8
        )

        # Bloco RECEPÇÃO (azul)
        recepcao_box = BoxLayout(
            orientation='vertical',
            padding=[dp(20), dp(20)],
            spacing=dp(25),
            size_hint_y=0.9
        )
        with recepcao_box.canvas.before:
            Color(0.16, 0.5, 0.73, 1)
            self.recepcao_rect = RoundedRectangle(
                pos=recepcao_box.pos, size=recepcao_box.size, radius=[dp(25)]
            )
        recepcao_box.bind(pos=self._update_recepcao_rect, size=self._update_recepcao_rect)

        recepcao_label = Label(
            text='SENHAS PARA A RECEPÇÃO',
            font_size=sp(32),
            bold=True,
            color=(1, 1, 1, 1),
            size_hint_y=0.15,
            halign='center',
            valign='middle'
        )
        recepcao_label.bind(size=recepcao_label.setter('text_size'))
        recepcao_box.add_widget(recepcao_label)

        self.btn_comum = RoundedButton(
            text='COMUM',
            font_size=sp(36),
            bold=True,
            background_color=(0.0, 0.6, 0.3, 1),
            color=(1, 1, 1, 1),
            size_hint_y=0.35
        )
        self.btn_comum.bind(on_press=lambda x: self.emit_ticket(priority=False, queue_type='reception'))

        self.btn_pref = RoundedButton(
            text='PREFERENCIAL',
            font_size=sp(36),
            bold=True,
            background_color=(0.9, 0.5, 0.1, 1),
            color=(1, 1, 1, 1),
            size_hint_y=0.35
        )
        self.btn_pref.bind(on_press=lambda x: self.emit_ticket(priority=True, queue_type='reception'))

        recepcao_box.add_widget(self.btn_comum)
        recepcao_box.add_widget(self.btn_pref)

        content.add_widget(recepcao_box)
        main_layout.add_widget(content)

        # ========== RODAPÉ ==========
        footer = BoxLayout(
            size_hint_y=0.08,
            orientation='horizontal',
            padding=[dp(5), dp(5)]
        )
        with footer.canvas.before:
            Color(0.05, 0.1, 0.2, 1)
            self.footer_rect = Rectangle(size=footer.size, pos=footer.pos)
        footer.bind(pos=self._update_footer_rect, size=self._update_footer_rect)

        footer_label = Label(
            text='Sistema de Controle de Atendimento - Auto-atendimento',
            font_size=sp(14),
            color=(0.8, 0.9, 1, 1),
            halign='center',
            valign='middle'
        )
        footer_label.bind(size=footer_label.setter('text_size'))
        footer.add_widget(footer_label)
        main_layout.add_widget(footer)

        self.add_widget(main_layout)

    # ========== MÉTODOS AUXILIARES ==========
    def _update_recepcao_rect(self, instance, value):
        self.recepcao_rect.pos = instance.pos
        self.recepcao_rect.size = instance.size

    def _update_bg(self, instance, value):
        self.bg_rect.pos = instance.pos
        self.bg_rect.size = instance.size

    def _update_header_rect(self, instance, value):
        self.header_rect.pos = instance.pos
        self.header_rect.size = instance.size

    def _update_footer_rect(self, instance, value):
        self.footer_rect.pos = instance.pos
        self.footer_rect.size = instance.size

    def _update_title_text_size(self, instance, size):
        instance.text_size = (size[0] * 0.9, None)

    def on_title_touch(self, instance, touch):
        if not instance.collide_point(*touch.pos):
            return
        if self.tap_timeout:
            Clock.unschedule(self.tap_timeout)
        self.tap_count += 1
        if self.tap_count >= 3:
            self.go_to_config()
            self.tap_count = 0
        else:
            self.tap_timeout = Clock.schedule_once(lambda dt: self.reset_tap_count(), 1)

    def reset_tap_count(self):
        self.tap_count = 0
        self.tap_timeout = None

    def go_to_config(self):
        app = App.get_running_app()
        keep_screen_on(False)
        app.sm.current = 'config'

    # ------------------------------------------------------------
    # EMISSÃO COM RECONEXÃO E TRATAMENTO DE ERROS (NÃO BLOQUEIA A UI)
    # ------------------------------------------------------------
    def emit_ticket(self, priority, queue_type):
        # Previne múltiplos toques enquanto processa
        if self.is_processing:
            self.show_message('Aguarde', 'Processando solicitação anterior...', auto_close=2)
            return

        # Desabilita botões e marca como processando
        self.btn_comum.disabled = True
        self.btn_pref.disabled = True
        self.is_processing = True

        # Inicia a emissão em uma thread separada para não congelar a UI
        threading.Thread(target=self._emit_ticket_thread, args=(priority, queue_type), daemon=True).start()

    def _emit_ticket_thread(self, priority, queue_type):
        """Thread que faz a requisição HTTP e trata o resultado."""
        app = App.get_running_app()
        server_url = app.config_data.get('server_url')
        token = app.config_data.get('token')

        # Verifica configuração
        if not server_url or not token:
            Clock.schedule_once(lambda dt: self.show_message('Erro', 'Configuração incompleta. Reconfigure o sistema.', auto_close=5), 0)
            Clock.schedule_once(lambda dt: self.go_to_config(), 5)
            self._enable_buttons()
            return

        # Verifica conectividade rápida (opcional, mas evita timeout longo)
        try:
            import socket
            host = server_url.replace('http://', '').split(':')[0]
            port = int(server_url.split(':')[-1]) if ':' in server_url else 5000
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)
            sock.connect((host, port))
            sock.close()
        except Exception:
            Clock.schedule_once(lambda dt: self.show_message('Erro', f'Servidor não está acessível.\nVerifique IP: {server_url}', auto_close=5), 0)
            self._enable_buttons()
            return

        max_attempts = 2
        for attempt in range(1, max_attempts + 1):
            try:
                headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
                payload = {
                    'code': None,
                    'priority': priority,
                    'name': None,
                    'queue_type': queue_type
                }
                response = requests.post(
                    f"{server_url}/api/ticket",
                    json=payload,
                    headers=headers,
                    timeout=10
                )

                if response.status_code == 200:
                    data = response.json()
                    ticket = data['ticket']
                    # Inicia impressão em thread separada
                    threading.Thread(target=self._print_ticket_thread, args=(ticket,), daemon=True).start()
                    Clock.schedule_once(lambda dt, t=ticket: self.show_message('Sucesso', f'Senha {t} emitida!\nImprimindo...', auto_close=3), 0)
                    self._enable_buttons()
                    return

                elif response.status_code == 429:
                    Clock.schedule_once(lambda dt, a=attempt: self.show_message('Aviso', f'Servidor ocupado. Tentativa {a}/{max_attempts}...', auto_close=3), 0)
                    time.sleep(2)

                else:
                    error = response.json().get('error', 'Erro desconhecido')
                    Clock.schedule_once(lambda dt, e=error: self.show_message('Erro', f'Falha: {e}', auto_close=5), 0)
                    break

            except requests.exceptions.ConnectTimeout:
                Clock.schedule_once(lambda dt, a=attempt: self.show_message('Aviso', f'Timeout na conexão (tentativa {a}/{max_attempts}).', auto_close=3), 0)
                if attempt < max_attempts:
                    time.sleep(2)
            except requests.exceptions.ConnectionError:
                Clock.schedule_once(lambda dt, a=attempt: self.show_message('Erro', f'Conexão perdida (tentativa {a}/{max_attempts}).', auto_close=3), 0)
                if attempt < max_attempts:
                    time.sleep(2)
            except Exception as e:
                Clock.schedule_once(lambda dt, err=str(e)[:100]: self.show_message('Erro', f'Erro: {err}', auto_close=5), 0)
                break

        # Se chegou aqui, todas as tentativas falharam
        Clock.schedule_once(lambda dt: self.show_message('Erro', 'Não foi possível emitir a senha.\nVerifique a rede e o servidor.', auto_close=5), 0)
        self._enable_buttons()

    def _enable_buttons(self):
        """Reabilita os botões na thread principal."""
        Clock.schedule_once(lambda dt: self._enable_buttons_ui(), 0)

    def _enable_buttons_ui(self):
        self.btn_comum.disabled = False
        self.btn_pref.disabled = False
        self.is_processing = False

    def _print_ticket_thread(self, ticket):
        """Thread de impressão com notificação de erro."""
        try:
            if platform == 'win':
                success = self.print_ticket_windows(ticket)
            else:
                success = self.print_ticket(ticket)
            if not success:
                Clock.schedule_once(lambda dt: self.show_message('Aviso', f'Falha na impressão da senha {ticket}.', auto_close=4), 0)
        except Exception as e:
            Logger.exception(f'Erro na impressão: {e}')
            Clock.schedule_once(lambda dt: self.show_message('Erro', f'Falha crítica na impressão: {str(e)[:80]}', auto_close=5), 0)

    # ========== IMPRESSÃO ==========
    def print_ticket(self, ticket):
        if not IS_ANDROID or not HAS_BLUETOOTH:
            Logger.error('Bluetooth não disponível')
            return False

        app = App.get_running_app()
        printer_mac = app.config_data.get('printer_mac')
        if not printer_mac:
            Logger.error('MAC da impressora não configurado')
            return False

        adapter = BluetoothAdapter.getDefaultAdapter()
        if adapter is None:
            Logger.error('Dispositivo não possui Bluetooth')
            return False

        device = adapter.getRemoteDevice(printer_mac)
        if device is None:
            Logger.error(f'Impressora {printer_mac} não encontrada')
            return False

        now = datetime.now().strftime('%d/%m/%Y %H:%M:%S')

        ESC = b'\x1B'
        GS = b'\x1D'

        INIT = ESC + b'@'
        CENTER = ESC + b'a' + b'\x01'
        BOLD_ON = ESC + b'E' + b'\x01'
        BOLD_OFF = ESC + b'E' + b'\x00'
        DOUBLE_BOTH = GS + b'!' + b'\x11'
        NORMAL = GS + b'!' + b'\x00'
        CUT = GS + b'V' + b'\x42' + b'\x00'

        escpos_data = INIT + CENTER + BOLD_ON + DOUBLE_BOTH
        escpos_data += "CASA CAI\n".encode('cp850', errors='replace')
        escpos_data += BOLD_OFF + NORMAL + CENTER
        escpos_data += ("=" * 32 + "\n").encode('cp850', errors='replace')
        escpos_data += DOUBLE_BOTH + BOLD_ON
        escpos_data += "SENHA\n".encode('cp850', errors='replace')
        escpos_data += NORMAL
        escpos_data += DOUBLE_BOTH + BOLD_ON
        escpos_data += f"\n   {ticket}   \n\n".encode('cp850', errors='replace')
        escpos_data += NORMAL + BOLD_OFF
        escpos_data += CENTER
        escpos_data += ("=" * 32 + "\n").encode('cp850', errors='replace')
        escpos_data += f"Data: {now}\n".encode('cp850', errors='replace')
        escpos_data += ("=" * 32 + "\n").encode('cp850', errors='replace')
        escpos_data += "\nAGUARDE NO PAINEL\n".encode('cp850', errors='replace')
        escpos_data += "\n\n\n\n".encode('cp850', errors='replace')
        escpos_data += CUT

        try:
            socket = device.createRfcommSocketToServiceRecord(SPP_UUID)
            socket.connect()
            out_stream = socket.getOutputStream()
            out_stream.write(escpos_data)
            out_stream.flush()
            socket.close()
            Logger.info(f'Impressão Bluetooth enviada - Senha: {ticket}')
            return True
        except Exception as e:
            Logger.error(f'Falha na impressão Bluetooth: {e}')
            return False

    def print_ticket_windows(self, ticket):
        try:
            from escpos.printer import Win32Raw
            import win32print
            printers = [p[2] for p in win32print.EnumPrinters(2)]
            print("Impressoras disponíveis:", printers)
            printer_name = "POS80 Printer"
            printer = Win32Raw(printer_name)

            ESC = b'\x1B'
            GS = b'\x1D'
            INIT = ESC + b'@'
            CENTER = ESC + b'a' + b'\x01'
            BOLD_ON = ESC + b'E' + b'\x01'
            BOLD_OFF = ESC + b'E' + b'\x00'
            DOUBLE_BOTH = GS + b'!' + b'\x11'
            NORMAL = GS + b'!' + b'\x00'
            CUT = GS + b'V' + b'\x42' + b'\x00'

            now = datetime.now().strftime('%d/%m/%Y %H:%M:%S')

            printer._raw(INIT)
            printer._raw(CENTER)
            printer._raw(BOLD_ON)
            printer._raw(DOUBLE_BOTH)
            printer.text("CASA CAI\n")
            printer._raw(BOLD_OFF)
            printer._raw(NORMAL)
            printer._raw(CENTER)
            printer.text("=" * 32 + "\n")
            printer._raw(DOUBLE_BOTH)
            printer._raw(BOLD_ON)
            printer.text("SENHA\n")
            printer._raw(NORMAL)
            printer._raw(DOUBLE_BOTH)
            printer._raw(BOLD_ON)
            printer.text(f"\n   {ticket}   \n\n")
            printer._raw(NORMAL)
            printer._raw(BOLD_OFF)
            printer._raw(CENTER)
            printer.text("=" * 32 + "\n")
            printer.text(f"Data: {now}\n")
            printer.text("=" * 32 + "\n")
            printer.text("\nAGUARDE NO PAINEL\n")
            printer.text("\n\n\n\n")
            printer._raw(CUT)
            printer.close()
            print(f"✅ Impressão enviada para {printer_name}")
            return True
        except Exception as e:
            print(f"❌ Falha na impressão Windows: {e}")
            return False

    def show_message(self, title, message, auto_close=3):
        # Fecha popup anterior se existir
        if self.current_popup and self.current_popup._window:
            self.current_popup.dismiss()
        content = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(15))
        content.add_widget(Label(text=message, font_size=sp(16), halign='center', valign='middle'))
        popup = Popup(title=title, content=content, size_hint=(0.8, 0.3), auto_dismiss=True)
        Clock.schedule_once(lambda dt: popup.dismiss() if popup._window else None, auto_close)
        popup.open()
        self.current_popup = popup


class KioskApp(App):
    CONFIG_FILE = 'config.json'

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.config_data = {'server_ip': '', 'server_url': '', 'printer_mac': '', 'token': ''}
        self.wake_lock = None

    def build(self):
        # Força a tela a ficar sempre ligada
        Window.fullscreen = True
        Window.keep_awake = True

        # Reforça keep_awake periodicamente
        Clock.schedule_interval(lambda dt: setattr(Window, 'keep_awake', True), 60)

        if IS_ANDROID:
            try:
                from android.permissions import request_permissions, Permission
                request_permissions([
                    Permission.INTERNET,
                    Permission.ACCESS_NETWORK_STATE,
                    Permission.BLUETOOTH,
                    Permission.BLUETOOTH_ADMIN,
                    Permission.BLUETOOTH_CONNECT,
                    Permission.BLUETOOTH_SCAN,
                    Permission.WAKE_LOCK
                ])
            except Exception as e:
                Logger.warning(f"Permissões: {e}")

        self.load_config()
        self.sm = ScreenManager()
        self.sm.add_widget(ConfigScreen(name='config'))
        self.sm.add_widget(MainScreen(name='main'))

        if (self.config_data.get('server_url') and
            self.config_data.get('printer_mac') and
            self.config_data.get('token')):
            Logger.info("Configurações carregadas. Iniciando na tela principal.")
            set_immersive_mode()
            keep_screen_on(True)
            self.sm.current = 'main'
        else:
            Logger.info("Nenhuma configuração salva. Exibindo tela de configuração.")
            self.sm.current = 'config'
        return self.sm

    def load_config(self):
        try:
            with open(self.CONFIG_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                self.config_data.update(data)
                Logger.info(f"Configurações carregadas: {self.config_data}")
        except FileNotFoundError:
            Logger.info("Arquivo de configuração não encontrado.")
        except Exception as e:
            Logger.error(f"Erro ao carregar config: {e}")

    def save_config(self):
        try:
            with open(self.CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config_data, f, indent=4)
            Logger.info("Configurações salvas.")
        except Exception as e:
            Logger.error(f"Erro ao salvar config: {e}")


if __name__ == '__main__':
    KioskApp().run()