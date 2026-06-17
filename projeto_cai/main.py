import sys
import json
import threading
from datetime import datetime
import os
import re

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
            Color(0, 0, 0, 0.3)
            RoundedRectangle(pos=(self.pos[0] + dp(2), self.pos[1] - dp(2)),
                             size=self.size, radius=[radius])
            bg = self._original_bg_color
            if self.state == 'down':
                Color(bg[0] * 0.7, bg[1] * 0.7, bg[2] * 0.7, bg[3])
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
            # password=False (padrão, visível)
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

        # ========== CONTEÚDO PRINCIPAL (DOIS RETÂNGULOS EMPILHADOS) ==========
        content = BoxLayout(
            orientation='vertical',
            padding=[dp(15), dp(10)],
            spacing=dp(15),
            size_hint_y=0.8
        )

        # ----- Bloco RECEPÇÃO (azul) -----
        recepcao_box = BoxLayout(
            orientation='vertical',
            padding=[dp(15), dp(10)],
            spacing=dp(10),
            size_hint_y=0.48
        )
        with recepcao_box.canvas.before:
            Color(0.16, 0.5, 0.73, 1)  # azul profissional
            self.recepcao_rect = RoundedRectangle(
                pos=recepcao_box.pos, size=recepcao_box.size, radius=[dp(20)]
            )
        recepcao_box.bind(pos=self._update_recepcao_rect, size=self._update_recepcao_rect)

        recepcao_label = Label(
            text='RECEPÇÃO',
            font_size=sp(28),
            bold=True,
            color=(1, 1, 1, 1),
            size_hint_y=0.2,
            halign='center',
            valign='middle'
        )
        recepcao_label.bind(size=recepcao_label.setter('text_size'))
        recepcao_box.add_widget(recepcao_label)

        # Botões lado a lado
        recepcao_buttons = BoxLayout(orientation='horizontal', spacing=dp(15), size_hint_y=0.7)
        btn_recepcao_comum = RoundedButton(
            text='COMUM',
            font_size=sp(28),
            bold=True,
            background_color=(0.0, 0.6, 0.3, 1),
            color=(1, 1, 1, 1)
        )
        btn_recepcao_comum.bind(on_press=lambda x: self.emit_ticket(priority=False, queue_type='reception'))

        btn_recepcao_pref = RoundedButton(
            text='PREFERENCIAL',
            font_size=sp(28),
            bold=True,
            background_color=(0.9, 0.5, 0.1, 1),
            color=(1, 1, 1, 1)
        )
        btn_recepcao_pref.bind(on_press=lambda x: self.emit_ticket(priority=True, queue_type='reception'))

        recepcao_buttons.add_widget(btn_recepcao_comum)
        recepcao_buttons.add_widget(btn_recepcao_pref)
        recepcao_box.add_widget(recepcao_buttons)

        # ----- Bloco AGENDADO (verde escuro) -----
        agendado_box = BoxLayout(
            orientation='vertical',
            padding=[dp(15), dp(10)],
            spacing=dp(10),
            size_hint_y=0.48
        )
        with agendado_box.canvas.before:
            Color(0.1, 0.3, 0.2, 1)  # verde escuro profissional
            self.agendado_rect = RoundedRectangle(
                pos=agendado_box.pos, size=agendado_box.size, radius=[dp(20)]
            )
        agendado_box.bind(pos=self._update_agendado_rect, size=self._update_agendado_rect)

        agendado_label = Label(
            text='AGENDADO',
            font_size=sp(28),
            bold=True,
            color=(1, 1, 1, 1),
            size_hint_y=0.2,
            halign='center',
            valign='middle'
        )
        agendado_label.bind(size=agendado_label.setter('text_size'))
        agendado_box.add_widget(agendado_label)

        # Botões lado a lado
        agendado_buttons = BoxLayout(orientation='horizontal', spacing=dp(15), size_hint_y=0.7)
        btn_agendado_comum = RoundedButton(
            text='COMUM',
            font_size=sp(28),
            bold=True,
            background_color=(0.0, 0.6, 0.3, 1),
            color=(1, 1, 1, 1)
        )
        btn_agendado_comum.bind(on_press=lambda x: self.emit_ticket(priority=False, queue_type='scheduled'))

        btn_agendado_pref = RoundedButton(
            text='PREFERENCIAL',
            font_size=sp(28),
            bold=True,
            background_color=(0.9, 0.5, 0.1, 1),
            color=(1, 1, 1, 1)
        )
        btn_agendado_pref.bind(on_press=lambda x: self.emit_ticket(priority=True, queue_type='scheduled'))

        agendado_buttons.add_widget(btn_agendado_comum)
        agendado_buttons.add_widget(btn_agendado_pref)
        agendado_box.add_widget(agendado_buttons)

        content.add_widget(recepcao_box)
        content.add_widget(agendado_box)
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

    def _update_agendado_rect(self, instance, value):
        self.agendado_rect.pos = instance.pos
        self.agendado_rect.size = instance.size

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

    def emit_ticket(self, priority, queue_type):
        app = App.get_running_app()
        server_url = app.config_data.get('server_url')
        token = app.config_data.get('token')
        if not server_url or not token:
            self.show_message('Erro', 'Configuração incompleta. Reconfigure o sistema.', auto_close=5)
            Clock.schedule_once(lambda dt: self.go_to_config(), 5)
            return

        headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
        payload = {
            'code': None,
            'priority': priority,
            'name': None,
            'queue_type': queue_type
        }
        try:
            response = requests.post(
                f"{server_url}/api/ticket",
                json=payload,
                headers=headers,
                timeout=10
            )
            if response.status_code == 200:
                data = response.json()
                ticket = data['ticket']
                if platform == 'win':
                    threading.Thread(target=self.print_ticket_windows, args=(ticket,), daemon=True).start()
                else:
                    threading.Thread(target=self.print_ticket, args=(ticket,), daemon=True).start()
                self.show_message('Sucesso', f'Senha {ticket} emitida! (Fila: {queue_type})\nImprimindo...', auto_close=3)
            else:
                error = response.json().get('error', 'Erro desconhecido')
                self.show_message('Erro', error, auto_close=5)
        except requests.exceptions.ConnectionError as e:
            Logger.exception('Falha de conexão')
            self.show_message('Erro', f'Não foi possível conectar ao servidor.\nVerifique o IP e a rede.\nDetalhe: {str(e)[:80]}', auto_close=5)
        except Exception as e:
            Logger.exception('Falha na emissão')
            self.show_message('Erro', f'Erro: {str(e)[:100]}', auto_close=5)

    def print_ticket(self, ticket):
        if not IS_ANDROID or not HAS_BLUETOOTH:
            Logger.error('Bluetooth não disponível')
            return

        app = App.get_running_app()
        printer_mac = app.config_data.get('printer_mac')
        if not printer_mac:
            Logger.error('MAC da impressora não configurado')
            return

        adapter = BluetoothAdapter.getDefaultAdapter()
        if adapter is None:
            Logger.error('Dispositivo não possui Bluetooth')
            return

        device = adapter.getRemoteDevice(printer_mac)
        if device is None:
            Logger.error(f'Impressora {printer_mac} não encontrada')
            return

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
        except Exception as e:
            Logger.error(f'Falha na impressão Bluetooth: {e}')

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
        Window.fullscreen = True
        if IS_ANDROID:
            try:
                from android.permissions import request_permissions, Permission
                request_permissions([
                    Permission.INTERNET,
                    Permission.ACCESS_NETWORK_STATE,
                    Permission.BLUETOOTH,
                    Permission.BLUETOOTH_ADMIN,
                    Permission.BLUETOOTH_CONNECT,
                    Permission.BLUETOOTH_SCAN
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