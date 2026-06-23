# 🏥 Sistema de Controle de Atendimento
![Versão](https://img.shields.io/badge/version-1.1.0-blue.svg)
![Python](https://img.shields.io/badge/python-3.9%2B-green.svg)
![Flask](https://img.shields.io/badge/flask-3.1.3-lightgrey.svg)
![License](https://img.shields.io/badge/license-MIT-orange.svg)

Sistema de gerenciamento de filas para atendimento ao público, com emissão, chamada e monitoramento de senhas em tempo real.

---

## 🚀 Visão Geral

O sistema permite organizar atendimentos com múltiplos pontos de emissão e chamada, incluindo suporte a impressão térmica, painel com áudio e integração com dispositivos móveis.

---

## ✨ Principais Funcionalidades

* Emissão de senhas (manual, automática e em lote)
* Chamada de senhas (próxima, repetição ou específica)
* Monitor público com exibição e áudio
* Histórico de atendimentos (CSV)
* Suporte a múltiplos terminais
* Impressão térmica (USB e Bluetooth)
* Autenticação via token
* Atualização automática do sistema

---

## 🧱 Arquitetura

### Backend

* Python 3.9+
* Flask (API REST)
* PyQt5 (interface desktop)
* Waitress (servidor WSGI)

### Frontend Web

* HTML, CSS, JavaScript
* Web Speech API (áudio no monitor)

### Mobile (Android)

* Kivy
* Buildozer
* Integração ESC/POS

---

## 📁 Estrutura do Projeto

```
projeto-casa-cai/
├── servidor.py
├── projeto_cai/
│   └── main.py
├── templates/
├── static/
├── logs/
├── atendimentos/
├── requirements.txt
└── token.conf
```

---

## ⚙️ Instalação

```bash
git clone https://github.com/Npc-player/controle_de_chamada_de_senhas.git
cd controle_de_chamada_de_senhas

python -m venv venv
source venv/bin/activate  # Linux/macOS
venv\Scripts\activate     # Windows

pip install -r requirements.txt
python servidor.py
```

---

## 🌐 Acesso

* Monitor: http://localhost:5000/monitor
* Atendente: http://localhost:5000/atendimento
* Emissor: http://localhost:5000/emissor

---

## 🔧 Compilação

### Windows (Executável)

```bash
pyinstaller --onefile --noconsole --add-data "templates;templates" --add-data "static;static" --icon=static/icone.ico --name=servidor_atendimento servidor.py
```

### Android (APK)

```bash
buildozer init
buildozer -v android debug
```

---

## 🔐 Configuração

### Token

Via arquivo `token.conf` ou variável de ambiente:

```bash
export SISTEMA_TOKEN="seu_token"
```

### Impressão

* USB (Windows via win32print)
* Bluetooth (Android)
* Padrão ESC/POS – 80mm

---

## 🔄 Atualizações

Verificação automática a cada 5 minutos ou manual via interface.

---

## 📄 Licença

MIT

---

## 👨‍💻 Autor

Nelson Carvalho
📧 [nelson77carvalho@gmail.com](mailto:nelson77carvalho@gmail.com)

---

## 📞 Suporte

Abra uma issue no repositório.
