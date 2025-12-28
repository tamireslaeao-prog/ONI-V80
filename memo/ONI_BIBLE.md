# 📖 ONI - OMEGA NEURAL INTERFACE
## Bíblia Completa do Desenvolvedor v3.0

> **Sistema de Automação de Desktop com Inteligência Artificial**
> 
> ONI = Corpo (ponte para desktop) | Antigravity = Cérebro (IA planejadora)

---

# 📚 ÍNDICE

1. [Introdução e Conceito](#1-introdução-e-conceito)
2. [Pré-requisitos do Sistema](#2-pré-requisitos-do-sistema)
3. [Instalação Passo a Passo](#3-instalação-passo-a-passo)
4. [Estrutura do Projeto](#4-estrutura-do-projeto)
5. [Arquitetura do Sistema](#5-arquitetura-do-sistema)
6. [Configuração (.env)](#6-configuração-env)
7. [API REST - Endpoints](#7-api-rest---endpoints)
8. [Fluxo de Funcionamento](#8-fluxo-de-funcionamento)
9. [Componentes Internos](#9-componentes-internos)
10. [Dashboard Web](#10-dashboard-web)
11. [Integração com Antigravity](#11-integração-com-antigravity)
12. [Troubleshooting](#12-troubleshooting)
13. [Referência Rápida](#13-referência-rápida)

---


# 1. INTRODUÇÃO E CONCEITO

## 1.1 O que é o ONI?

O **ONI (Omega Neural Interface)** é um servidor de automação de desktop que permite que uma IA externa (como o Antigravity/Claude) controle o computador Windows através de APIs REST.

### Analogia Simples:
- **ONI** = O **CORPO** - Vê a tela, move o mouse, digita no teclado
- **Antigravity** = O **CÉREBRO** - Pensa, planeja, decide o que fazer
- **API REST** = O **SISTEMA NERVOSO** - Conecta cérebro ao corpo

## 1.2 ONI v5.2 "God Mode" (Novo!) 🚀

A versão 5.2 introduz inteligência cognitiva profunda no "corpo":

| Feature | Descrição |
|---------|-----------|
| 🧠 **Cognitive Memory** | Banco de dados (SQLite) que aprende com falhas passadas. Bloqueia ações em "zonas mortas". |
| ⏳ **Temporal Stability** | O agente "espera" animações e loadings terminarem antes de clicar. |
| 👁️ **Smart Click v5** | Verifica sucesso com 3 sentidos: Visão (dHash), Texto (OCR) e Estrutura (Window). |
| ⚡ **Smart OCR Cache** | Memoriza leituras de texto, tornando retries instantâneos (0ms). |

## 1.3 Capacidades

| Capacidade | Descrição |
|------------|-----------|
| 👁️ **Visão** | Captura screenshots da tela em tempo real |
| 🖱️ **Mouse** | Clica, arrasta, move em coordenadas |
| ⌨️ **Teclado** | Digita texto, envia atalhos (Ctrl+C, etc) |
| 🪟 **Janelas** | Detecta janela ativa, lê títulos |
| 🌳 **UI Tree** | Lê elementos de interface (botões, campos) |
| 🤖 **Agente** | Execução autônoma de tarefas complexas |

## 1.4 🚫 REGRA CRÍTICA PARA INTEGRAÇÃO COM IA

**ABSOLUTAMENTE PROIBIDO:**

Quando uma IA externa (como Antigravity/Claude) está controlando o ONI:

❌ **NUNCA criar scripts Python (.py) para executar ações**
❌ **NUNCA usar intermediários para chamar a API**
❌ **NUNCA criar arquivos de automação**

✅ **SEMPRE usar diretamente `read_url_content("http://localhost:8000/api/...")`**
✅ **SEMPRE seguir VER → PENSAR → AGIR → VERIFICAR**

**Motivo:** A API REST do ONI foi projetada para controle direto. Scripts adicionam complexidade desnecessária e dificultam debug.

---

# 2. PRÉ-REQUISITOS DO SISTEMA

## 2.1 Hardware Mínimo
- **CPU**: Intel Core i5 ou AMD Ryzen 5 (ou superior)
- **RAM**: 8 GB (16 GB recomendado)
- **GPU**: Opcional (acelera alguns modelos de IA locais)
- **Armazenamento**: 2 GB livres para o ONI + dependências

## 2.2 Software Necessário

### Obrigatório:
| Software | Versão | Download |
|----------|--------|----------|
| Windows | 10/11 64-bit | - |
| Python | 3.11 ou 3.12 | https://python.org/downloads |
| Git | Qualquer | https://git-scm.com/download/win |

### Opcional (para recursos avançados):
| Software | Uso | Download |
|----------|-----|----------|
| Tesseract OCR | Leitura de texto em imagens | https://github.com/UB-Mannheim/tesseract/wiki |
| Visual Studio Build Tools | Compilação de dependências C++ | https://visualstudio.microsoft.com/visual-cpp-build-tools/ |

## 2.3 Instalando Python (Passo a Passo)

1. Acesse https://www.python.org/downloads/
2. Baixe Python 3.12.x (64-bit)
3. **IMPORTANTE**: Marque ✅ "Add Python to PATH" na instalação
4. Clique em "Install Now"
5. Verifique no terminal:
   ```powershell
   python --version
   # Deve mostrar: Python 3.12.x
   ```

---

# 3. INSTALAÇÃO PASSO A PASSO

## 3.1 Obtendo o Código

```powershell
# Opção 1: Se já tem o projeto
cd "C:\Users\user\Desktop\ONI V1"

# Opção 2: Clonar de um repositório (se disponível)
git clone <URL_DO_REPOSITORIO> "ONI V1"
cd "ONI V1"
```

## 3.2 Instalação Automática (Recomendado)

```powershell
# Execute o instalador
.\install.bat
```

O `install.bat` faz automaticamente:
1. ✅ Verifica se Python está instalado
2. ✅ Cria ambiente virtual (`venv/`)
3. ✅ Instala todas as dependências
4. ✅ Cria diretórios necessários

## 3.3 Instalação Manual (Alternativa)

```powershell
# 1. Criar ambiente virtual
python -m venv venv

# 2. Ativar ambiente
.\venv\Scripts\activate

# 3. Atualizar pip
python -m pip install --upgrade pip

# 4. Instalar dependências
pip install -r requirements.txt

# 5. Criar diretórios
mkdir data, data\cache, data\logs, data\db, models -Force
```

## 3.4 Configuração do .env

Crie ou edite o arquivo `.env` na raiz:

```env
# Configuração Mínima
DEBUG=false
APP_NAME=Omega Neural Interface
APP_VERSION=3.0.0

# Servidor
API__HOST=0.0.0.0
API__PORT=8000

# LLM (escolha um)
GEMINI_API_KEY=sua_chave_aqui
# ou
OPENROUTER_API_KEY=sua_chave_aqui

# Agente
AGENT__MODE=supervised
```

## 3.5 Iniciando o Servidor

```powershell
# Opção 1: Com o BAT
.\run.bat

# Opção 2: Diretamente
python run.py
```

### Verificando se funcionou:
- Abra o navegador em: http://localhost:8000
- Deve ver o Dashboard do ONI
- No terminal deve aparecer: `oni_ready`

---

# 4. ESTRUTURA DO PROJETO

```
ONI V1/
│
├── 📄 .env                    # Configurações e chaves de API
├── 📄 run.py                  # Entry point principal
├── 📄 run.bat                 # Script para iniciar (Windows)
├── 📄 stop.bat                # Script para parar
├── 📄 install.bat             # Instalador automático
├── 📄 clean.bat               # Limpeza de cache
├── 📄 requirements.txt        # Dependências Python
├── 📄 ONI_BIBLE.md            # Esta documentação
│
├── 📁 app/                    # 🎯 CÓDIGO PRINCIPAL
│   ├── 📄 main.py             # Aplicação FastAPI
│   ├── 📄 utils.py            # Utilitários gerais
│   │
│   ├── 📁 api/                # Endpoints da API
│   │   ├── 📁 routes/
│   │   │   ├── 📄 antigravity.py  # ⭐ ENDPOINTS PARA IA EXTERNA
│   │   │   ├── 📄 agent.py        # Controle do agente
│   │   │   ├── 📄 health.py       # Health check
│   │   │   └── 📄 vision.py       # Endpoints de visão
│   │   └── 📄 websocket.py    # Comunicação em tempo real
│   │
│   ├── 📁 core/               # Núcleo do sistema
│   │   ├── 📄 config.py       # Configurações (lê .env)
│   │   ├── 📄 dependencies.py # Container de injeção de dependência
│   │   ├── 📄 events.py       # Sistema de eventos
│   │   └── 📄 exceptions.py   # Exceções customizadas
│   │
│   ├── 📁 agent/              # Agente de IA
│   │   ├── 📄 hybrid_agent.py # ⭐ Agente principal v3.0
│   │   ├── 📄 core.py         # Agente cognitivo legado
│   │   ├── 📄 planner.py      # Planejamento de tarefas
│   │   ├── 📄 reasoning.py    # Raciocínio e decisão
│   │   ├── 📄 reflection.py   # Auto-avaliação
│   │   └── 📄 routines.py     # Rotinas pré-programadas
│   │
│   ├── 📁 infrastructure/     # Subsistemas
│   │   ├── 📁 vision/         # Captura de tela e OCR
│   │   │   ├── 📄 capture.py      # Screenshot
│   │   │   ├── 📄 semantic_locator.py  # Localização por texto
│   │   │   └── 📁 ocr/            # Engines de OCR
│   │   │
│   │   ├── 📁 actuation/      # Controle de entrada
│   │   │   ├── 📄 mouse.py        # Controle do mouse
│   │   │   ├── 📄 keyboard.py     # Controle do teclado
│   │   │   └── 📄 window_manager.py  # Gerenciamento de janelas
│   │   │
│   │   ├── 📁 llm/            # Provedores de IA
│   │   │   ├── 📄 providers.py    # Gemini, OpenRouter, etc
│   │   │   ├── 📄 zai_provider.py # Provider ZAI/GLM
│   │   │   └── 📄 mistral_provider.py # Provider Mistral
│   │   │
│   │   ├── 📁 memory/         # Sistema de memória
│   │   └── 📁 monitoring/     # Logs e métricas
│   │
│   └── 📁 grounding/          # Localização visual
│       ├── 📄 hybrid.py       # Grounding híbrido
│       └── 📄 ui_tars.py      # UI-TARS provider
│
├── 📁 static/                 # Dashboard web
│   ├── 📄 index.html
│   ├── 📁 css/
│   └── 📁 js/
│
├── 📁 data/                   # Dados persistentes
│   ├── 📁 cache/              # Cache temporário
│   ├── 📁 logs/               # Arquivos de log
│   └── 📁 db/                 # Banco SQLite
│
└── 📁 venv/                   # Ambiente virtual Python
```

---

# 5. ARQUITETURA DO SISTEMA

## 5.1 Diagrama de Componentes

```
┌─────────────────────────────────────────────────────────────────┐
│                        IA EXTERNA (Antigravity)                  │
│                    (Claude, GPT, Gemini, etc.)                   │
└─────────────────────────────┬───────────────────────────────────┘
                              │ HTTP/REST
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                         ONI SERVER                               │
│                     (FastAPI @ :8000)                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐              │
│  │   /api/     │  │   /api/     │  │   /api/     │              │
│  │ screenshot  │  │   keys      │  │   click     │              │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘              │
│         │                │                │                      │
│         ▼                ▼                ▼                      │
│  ┌──────────────────────────────────────────────┐               │
│  │              INFRASTRUCTURE                   │               │
│  │  ┌────────┐  ┌────────┐  ┌────────┐         │               │
│  │  │ Vision │  │Keyboard│  │ Mouse  │         │               │
│  │  │ (mss)  │  │(pyauto)│  │(pyauto)│         │               │
│  │  └────────┘  └────────┘  └────────┘         │               │
│  └──────────────────────────────────────────────┘               │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     WINDOWS DESKTOP                              │
│              (Tela, Janelas, Aplicativos)                        │
└─────────────────────────────────────────────────────────────────┘
```

## 5.2 Fluxo de uma Requisição

```
1. IA faz request GET http://localhost:8000/api/screenshot
   │
2. FastAPI recebe e roteia para antigravity.py
   │
3. Vision system captura a tela com mss
   │
4. Imagem é convertida para base64 + salva em C:/temp/oni_screenshot.png
   │
5. JSON retornado: {"image": "base64...", "resolution": "1920x1080", "saved_path": "..."}
   │
6. IA usa view_file para ver a imagem e decidir próxima ação
```

---

# 6. CONFIGURAÇÃO (.env)

## 6.1 Arquivo .env Completo

```env
# =====================================================
# ONI v3.0 - CONFIGURAÇÃO COMPLETA
# =====================================================

# === APLICAÇÃO ===
DEBUG=false
APP_NAME=Omega Neural Interface
APP_VERSION=3.0.0

# === SERVIDOR API ===
API__HOST=0.0.0.0
API__PORT=8000

# === PROVEDORES DE LLM ===
# Escolha UM ou configure múltiplos para fallback

# Google Gemini (Recomendado - grátis)
GEMINI_API_KEY=sua_chave_aqui
GEMINI_MODEL=gemini-2.0-flash-exp

# OpenRouter (Múltiplos modelos)
OPENROUTER_API_KEY=sua_chave_aqui
OPENROUTER_MODEL=meta-llama/llama-3.2-3b-instruct:free

# Mistral AI
MISTRAL_API_KEY=sua_chave_aqui
MISTRAL_MODEL=mistral-small-latest

# ZAI (GLM-4 com visão)
ZAI_API_KEY=sua_chave_aqui
ZAI_MODEL=glm-4.6v-flash

# HuggingFace
HUGGINGFACE_API_KEY=sua_chave_aqui
HUGGINGFACE_MODEL=mistralai/Mistral-7B-Instruct-v0.2

# === AGENTE ===
AGENT__MODE=supervised  # autonomous, supervised, manual

# === VISÃO ===
VISION__CAPTURE_FPS=30

# === ATUAÇÃO ===
ACTUATION__TYPING_WPM=60
ACTUATION__MOVEMENT_DURATION=0.3

# === MEMÓRIA ===
MEMORY__SQLITE_PATH=data/db/episodic.db

# === MONITORING ===
MONITORING__LOG_LEVEL=INFO
```

## 6.2 Onde Obter as Chaves de API

| Provedor | URL | Gratuito? |
|----------|-----|-----------|
| Google Gemini | https://aistudio.google.com/app/apikey | ✅ Sim |
| OpenRouter | https://openrouter.ai/keys | ✅ Tier grátis |
| Mistral | https://console.mistral.ai/api-keys | ✅ Tier grátis |
| HuggingFace | https://huggingface.co/settings/tokens | ✅ Sim |

---

# 7. API REST - ENDPOINTS

## 7.1 Endpoints GET (Acesso Direto)

Estes endpoints são chamáveis via `read_url_content` pelo Antigravity:

### 📸 Screenshot
```
GET /api/screenshot

Retorna:
{
  "image": "base64...",
  "resolution": "1920x1080",
  "format": "jpeg",
  "saved_path": "C:/temp/oni_screenshot.png"
}
```

### 🪟 Janela Ativa (NOVO v3.1!)
```
GET /api/active-window

CRÍTICO: Use ANTES de qualquer ação para saber qual app está em foco!

Retorna:
{
  "success": true,
  "title": "CorelDRAW - logo.cdr",    // Título da janela
  "process_name": "CorelDRW.exe",      // Nome do processo
  "process_id": 12345,                  // PID
  "x": 0, "y": 0,                       // Posição
  "width": 1920, "height": 1080,        // Tamanho
  "is_maximized": true,
  "is_minimized": false
}

USO OBRIGATÓRIO:
1. SEMPRE chamar este endpoint antes de executar ações
2. Verificar se o app correto está em foco
3. Se não estiver, usar Alt+Tab ou abrir o app
```

### 📸 Screenshot Melhorado com OCR (NOVO v3.1!)
```
GET /api/screenshot-enhanced
GET /api/screenshot-enhanced?include_ocr=true
GET /api/screenshot-enhanced?ocr_region=100,100,500,300

MELHOR que /screenshot porque:
1. Retorna título da janela ativa
2. Extrai texto da tela via OCR
3. Mostra posição do mouse

Retorna:
{
  "image": "base64...",
  "resolution": "1920x1080",
  "saved_path": "C:/temp/oni_screenshot.png",
  
  // NOVO: Info da janela ativa
  "active_window_title": "CorelDRAW - logo.cdr",
  "active_window_process": "CorelDRW.exe",
  
  // NOVO: Texto extraído via OCR
  "ocr_text": "Arquivo Editar Exibir Objeto...",
  "ocr_words": [
    {"text": "Arquivo", "x": 10, "y": 5, "width": 50, "height": 15, "confidence": 95},
    ...
  ],
  
  // NOVO: Posição do mouse
  "mouse_x": 500,
  "mouse_y": 300,
  "mouse_in_primary_monitor": true
}

Quando usar:
- Para SABER qual app está em foco
- Para LER texto na tela (tooltips, menus)
- Para VERIFICAR se ações tiveram efeito
```

### ⌨️ Enviar Teclas
```
GET /api/keys?keys=ctrl,n

Parâmetros:
- keys: Teclas separadas por vírgula
- delay: Delay após (default 0.1)

Exemplos:
/api/keys?keys=ctrl,c          # Copiar
/api/keys?keys=ctrl,v          # Colar
/api/keys?keys=alt,f4          # Fechar janela
/api/keys?keys=enter           # Enter
/api/keys?keys=tab             # Tab
/api/keys?keys=ctrl,shift,s    # Salvar como
```

### ✍️ Digitar Texto
```
GET /api/type?text=Hello World

Parâmetros:
- text: Texto a digitar
- interval: Intervalo entre caracteres (default 0.02)
- use_clipboard: Se true, usa Ctrl+V (para caracteres especiais)

Exemplos:
/api/type?text=documento.pdf
/api/type?text=Olá Mundo&use_clipboard=true
```

### 🖱️ Clicar
```
GET /api/click?x=500&y=300

Parâmetros:
- x, y: Coordenadas do clique
- button: left, right, middle (default left)
- clicks: Número de cliques (default 1)

Exemplos:
/api/click?x=960&y=540                    # Clique simples
/api/click?x=100&y=100&clicks=2           # Duplo clique
/api/click?x=500&y=300&button=right       # Clique direito
```

### 🚀 Abrir Aplicativo
```
GET /api/open?name=After Effects&wait=5

Parâmetros:
- name: Nome do aplicativo
- wait: Segundos para aguardar abertura (default 3)

Exemplos:
/api/open?name=notepad
/api/open?name=photoshop&wait=10
/api/open?name=chrome&wait=3
```

### 🎬 Sequência de Ações
```
GET /api/seq?actions=keys:ctrl,n|wait:1|type:1080|keys:tab|type:1920

Formato: ação:parâmetros|ação:parâmetros|...

Ações disponíveis:
- keys:ctrl,n     → Atalho de teclado
- press:enter     → Tecla única
- type:texto      → Digitar
- paste:texto     → Colar via Ctrl+V
- click:x,y       → Clicar
- wait:segundos   → Aguardar

Exemplo completo (criar composição After Effects):
/api/seq?actions=keys:ctrl,n|wait:0.5|type:1080|keys:tab|keys:tab|type:1920|keys:tab|keys:tab|keys:tab|type:900|keys:enter
```

### 🔧 Ação Genérica
```
GET /api/do?action=click&x=500&y=300

Parâmetros:
- action: click, double_click, right_click, type, hotkey, move, drag, scroll, wait
- x, y: Coordenadas (para ações de mouse)
- text: Texto (para type)
- keys: Teclas (para hotkey)
- delay: Tempo de espera (para wait)
```

### 🌳 Árvore de UI
```
GET /api/ui-tree

Retorna elementos de interface da janela ativa:
{
  "active_window": "Notepad",
  "elements": [
    {"id": 0, "role": "Button", "title": "File", "x": 10, "y": 30, "width": 50, "height": 20},
    ...
  ],
  "count": 45
}
```

### ℹ️ Info da Tela
```
GET /api/screen-info

Retorna:
{
  "resolution": "1920x1080",
  "active_window": "Visual Studio Code"
}
```

## 7.2 Endpoints POST (Ações Complexas)

### Executar Ação
```
POST /api/action
Content-Type: application/json

{
  "action": "click",
  "params": {"x": 500, "y": 300}
}

Ações suportadas:
- click: {x, y}
- type: {text}
- hotkey: {keys: ["ctrl", "n"]}
- drag: {x1, y1, x2, y2}
- wait: {seconds}
```

---

# 8. FLUXO DE FUNCIONAMENTO

## 8.1 Ciclo VER → PENSAR → AGIR → VERIFICAR (v3.1 ATUALIZADO!)

O Antigravity usa este ciclo para controlar o desktop:

```
┌─────────────────────────────────────────────────────────────┐
│                         VER                                  │
│  1. read_url_content("/api/active-window") ← NOVO: SEMPRE!   │
│  2. read_url_content("/api/screenshot-enhanced") ← COM OCR!  │
│  3. view_file("C:/temp/oni_screenshot.png")                  │
│  4. ESCREVER Análise Visual (formato obrigatório abaixo)     │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                       PENSAR                                 │
│  1. O app correto está em foco? (verificar active_window)    │
│  2. O mouse está no monitor correto?                         │
│  3. Qual elemento preciso interagir?                         │
│  4. Quais coordenadas/teclas usar?                           │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                        AGIR                                  │
│  1. Executar APENAS UMA ação                                 │
│  2. Usar o endpoint correto                                  │
│  3. Documentar a ação executada                              │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                      VERIFICAR                               │
│  1. Capturar nova screenshot                                 │
│  2. Confirmar que a ação teve o efeito esperado              │
│  3. Se falhou, analisar e corrigir                           │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
                  (Volta para VER)
```

## 8.2 🚨 PROTOCOLO DE ANÁLISE VISUAL OBRIGATÓRIO (NOVO v3.1!)

**ANTES de qualquer ação**, Antigravity DEVE escrever:

```markdown
## 👁️ ANÁLISE VISUAL OBRIGATÓRIA
- **Janela Ativa:** [título exato do active_window]
- **Processo:** [nome do processo]  
- **Mouse:** (X, Y) - No monitor primário: [Sim/Não]
- **Elementos Visíveis:** [lista do que realmente vê]
- **Texto OCR Relevante:** [texto encontrado via OCR]
- **Próxima Ação:** [o que vai fazer e porquê]
```

### Por que isso é obrigatório?

| Problema Anterior | Solução Nova |
|-------------------|--------------|
| ❌ Assumir que app estava aberto | ✅ Verificar /api/active-window |
| ❌ Inventar o que via na tela | ✅ Documentar análise visual |
| ❌ Clicar sem verificar posição | ✅ Checar mouse_in_primary_monitor |
| ❌ Não ler tooltips/menus | ✅ Usar OCR para extrair texto |
| ❌ Não verificar resultado | ✅ Capturar screenshot após ação |

## 8.2 Exemplo Prático: Abrir Notepad e Escrever

```python
# 1. VER - Capturar tela inicial
read_url_content("http://localhost:8000/api/screenshot")

# 2. AGIR - Abrir Notepad
read_url_content("http://localhost:8000/api/open?name=notepad&wait=2")

# 3. VER - Verificar se abriu
read_url_content("http://localhost:8000/api/screenshot")
view_file("C:/temp/oni_screenshot.png")

# 4. AGIR - Digitar texto
read_url_content("http://localhost:8000/api/type?text=Hello World!")

# 5. AGIR - Salvar (Ctrl+S)
read_url_content("http://localhost:8000/api/keys?keys=ctrl,s")

# 6. VER - Verificar diálogo de salvar
read_url_content("http://localhost:8000/api/screenshot")
```

---

# 9. COMPONENTES INTERNOS

## 9.1 FastAPI (main.py)

O servidor é construído com FastAPI:

```python
# Inicialização (simplificada)
from fastapi import FastAPI
app = FastAPI(title="ONI", version="3.0.0")

# Rotas são incluídas de:
# - app/api/routes/antigravity.py  → /api/*
# - app/api/routes/health.py       → /api/v1/health
# - app/api/routes/agent.py        → /api/v1/agent
# - app/api/routes/vision.py       → /api/v1/vision

# WebSocket para dashboard:
# - /ws/neural
```

## 9.2 Vision System (infrastructure/vision/)

```python
# Captura de tela usando mss (multi-screen screenshot)
from mss import mss
with mss() as sct:
    screenshot = sct.grab(sct.monitors[1])  # Monitor primário
```

## 9.3 Actuation (infrastructure/actuation/)

```python
# Controle via pyautogui
import pyautogui

pyautogui.click(x, y)           # Clicar
pyautogui.write("texto")        # Digitar
pyautogui.hotkey("ctrl", "n")   # Atalho
pyautogui.moveTo(x, y)          # Mover mouse
```

## 9.4 Container de Dependências (core/dependencies.py)

Sistema de injeção de dependência que gerencia componentes:

```python
container.register("vision", vision_system)
container.register("mouse", mouse)
container.register("keyboard", keyboard)
container.register("agent", agent)

# Acessar:
vision = container.get("vision")
```

---

# 10. DASHBOARD WEB

## 10.1 Acessando

Abra no navegador: http://localhost:8000

## 10.2 Funcionalidades

- **Live View**: Visualização em tempo real da tela
- **Goal Input**: Campo para inserir objetivos
- **Controls**: Play, Pause, Stop
- **Logs**: Visualização de logs do sistema
- **Thoughts**: Pensamentos do agente (quando usando LLM interno)

## 10.3 WebSocket

O dashboard se conecta via WebSocket para atualizações em tempo real:

```javascript
const ws = new WebSocket("ws://localhost:8000/ws/neural");

// Mensagens recebidas:
// - state_update: Status do agente
// - vision_frame: Frame de vídeo (base64)
// - thought: Pensamento do agente
// - log: Mensagem de log
```

---

# 11. INTEGRAÇÃO COM ANTIGRAVITY

## 11.1 O "Estalo" - Trigger Automático

O arquivo `~/.gemini/oni_integration.md` é injetado automaticamente em conversas do Antigravity, dando conhecimento sobre o ONI.

## 11.2 Regras de Integração

Estas regras devem estar nas configurações do Antigravity:

```markdown
# ONI Integration Rules

Tenho acesso ao ONI (Omega Neural Interface) rodando em localhost:8000.

## Endpoints Disponíveis
- GET /api/screenshot → Captura tela
- GET /api/keys?keys=... → Envia teclas
- GET /api/type?text=... → Digita texto
- GET /api/click?x=...&y=... → Clica
- GET /api/open?name=... → Abre app
- GET /api/seq?actions=... → Sequência

## Como Usar
1. Capturar screenshot: read_url_content("/api/screenshot")
2. Ver imagem: view_file("C:/temp/oni_screenshot.png")
3. Executar ação: read_url_content("/api/[ação]")
4. Repetir
```

## 11.3 Vantagens da Arquitetura

| Antes (browser_subagent) | Depois (read_url_content) |
|--------------------------|---------------------------|
| 6+ minutos por tarefa | ~10 segundos |
| Múltiplos intermediários | Acesso direto |
| Timeouts frequentes | Requests simples |
| Interpretação errada | Controle preciso |

---

# 12. TROUBLESHOOTING

## 12.1 Servidor não inicia

**Erro**: `Port 8000 already in use`
```powershell
# Matar processo na porta
netstat -ano | findstr :8000
taskkill /F /PID <PID>
```

**Erro**: `Module not found`
```powershell
# Reinstalar dependências
pip install -r requirements.txt
```

## 12.2 Screenshot não funciona

**Verificar**: Vision system inicializou?
```
# Nos logs deve aparecer:
vision_ready
```

**Testar manualmente**:
```powershell
curl http://localhost:8000/api/screenshot
```

## 12.3 Teclas não são enviadas

**Causa comum**: Janela errada está em foco

**Solução**: Use `/api/click` primeiro para focar a janela

## 12.4 Caracteres especiais não funcionam

**Use clipboard**:
```
/api/type?text=Composição&use_clipboard=true
```

## 12.5 Logs e Debug

```powershell
# Ver logs detalhados
set DEBUG=true
python run.py
```

---

# 13. REFERÊNCIA RÁPIDA

## 13.1 Atalhos Comuns

| Ação | Endpoint |
|------|----------|
| Novo | `/api/keys?keys=ctrl,n` |
| Abrir | `/api/keys?keys=ctrl,o` |
| Salvar | `/api/keys?keys=ctrl,s` |
| Salvar Como | `/api/keys?keys=ctrl,shift,s` |
| Fechar | `/api/keys?keys=alt,f4` |
| Copiar | `/api/keys?keys=ctrl,c` |
| Colar | `/api/keys?keys=ctrl,v` |
| Recortar | `/api/keys?keys=ctrl,x` |
| Desfazer | `/api/keys?keys=ctrl,z` |
| Refazer | `/api/keys?keys=ctrl,y` |
| Selecionar Tudo | `/api/keys?keys=ctrl,a` |
| Alt+Tab | `/api/keys?keys=alt,tab` |
| Win+D (Desktop) | `/api/keys?keys=win,d` |
| Print Screen | `/api/keys?keys=win,shift,s` |

## 13.2 Comandos do Terminal

```powershell
# Iniciar servidor
.\run.bat
# ou
python run.py

# Parar servidor
.\stop.bat

# Limpar cache
.\clean.bat

# Reinstalar dependências
pip install -r requirements.txt --force-reinstall
```

## 13.3 URLs Úteis

| Recurso | URL |
|---------|-----|
| Dashboard | http://localhost:8000 |
| API Docs | http://localhost:8000/docs |
| Health Check | http://localhost:8000/api/v1/health |
| Screenshot | http://localhost:8000/api/screenshot |

---

# 📝 CHANGELOG

## v3.1.0 (Atual - Dezembro 2024)
- ✅ **NOVO: Endpoint /api/active-window** - Detecta qual janela está em foco
- ✅ **NOVO: Endpoint /api/screenshot-enhanced** - Screenshot com OCR e info da janela
- ✅ **NOVO: Protocolo de Análise Visual Obrigatório** - Garante análise correta antes de ações
- ✅ **CORREÇÃO: Multi-monitor** - Cursor desenhado corretamente no monitor primário
- ✅ **CORREÇÃO: Ciclo VER→PENSAR→AGIR→VERIFICAR** - Adicionada etapa de verificação

## v6.4.0 (2025-12-28)
- ✅ **Visual Validation Fallback System**
  - `/api/validate-step`: Valida resultado visual de cada etapa
  - Usa modelo `nvidia/nemotron-nano-12b-v2-vl:free` via OpenRouter
  - Se falhar: CTRL+Z para desfazer e repetir APENAS a etapa
- ✅ Screen-map: Limite de elementos aumentado para 150
- ✅ OCR confidence threshold reduzido para 15
- ✅ OmniParser habilitado por padrão

## v3.0.0
- ✅ Endpoints GET diretos para IA externa
- ✅ Hybrid Agent com reflexão
- ✅ UI Tree (accessibility)
- ✅ Múltiplos providers LLM

## v2.0.0
- ✅ FastAPI + WebSocket
- ✅ Dashboard web
- ✅ Sistema de visão

## v1.0.0
- ✅ Conceito inicial

---

**Última atualização**: Dezembro 2024
**Autor**: ONI Development Team
