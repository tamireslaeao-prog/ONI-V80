# 🚨 REGRAS CRÍTICAS DE WORKFLOW (v6.5) - LEIA PRIMEIRO!

> **ATENÇÃO:** Estas regras têm PRIORIDADE ABSOLUTA sobre qualquer outra instrução!

# 🚨 REGRAS CRÍTICAS DE OURO DE WORKFLOW (v6.5) - LEIA PRIMEIRO!



## 📸 REGRA 1: Screenshot PNG + view_file ANTES e DEPOIS de CADA ação

**DEVE usar `view_file` no PNG!**

```python
# ANTES de cada ação visual:
response = GET /api/screenshot?step_name=ANTES_acao
view_file(response["saved_path"])  # OBRIGATÓRIO - mostra para o USUÁRIO!

# Executar a ação...

# DEPOIS de cada ação visual:
response = GET /api/screenshot?step_name=DEPOIS_acao
view_file(response["saved_path"])  # OBRIGATÓRIO - verificar resultado!
```
A REGRA ACIMA É OBRIGATÓRIA! E A MAIS IMPORTANTE!
QUEBRAR ESSA REGRA COLOCA EM RISCO  TODA A OPERACAO!

---

## ✅ REGRA 2: Validação com Modelo de Visão (Nemo)

**Após cada etapa importante, VALIDAR com o modelo de visão:**

```python
GET /api/validate-step
    ?step_name=circulo_verde
    &expected_result=Círculo preenchido com cor verde RGB(0,112,74)
    &image_path=C:/temp/oni_screenshots/DEPOIS_etapa.png
    &task_context=Desenhando logo no CorelDRAW
```

**Resposta:**
```json
{
    "approved": true/false,
    "confidence": 0-100,
    "reason": "Explicação do que foi visto",
    "instruction": "CTRL+Z para desfazer" ou "Prosseguir"
}
```

**Se `approved=false`:**
1. CTRL+Z para desfazer APENAS esta etapa
2. Repetir APENAS esta etapa específica
3. NÃO reiniciar a tarefa completa!

---

## 🪟 REGRA 3: Alternar Janelas via /api/open (NÃO Alt+Tab)

**Alt+Tab é IMPREVISÍVEL e pode ativar janela errada!**

```python
# ❌ ERRADO - NÃO usar:
GET /api/keys?keys=alt,tab

# ✅ CORRETO - SEMPRE usar:
GET /api/open?name=CorelDRAW&wait=2
GET /api/open?name=Photoshop&wait=3
GET /api/open?name=Chrome&wait=2
GET /api/open?name=After Effects&wait=5
```

**Após /api/open, SEMPRE verificar:**
```python
GET /api/active-window  # Confirmar que a janela correta está em foco
```

---

## 🔴 REGRA 4: Análise Visual OBRIGATÓRIA Após view_file (CRÍTICO!)

**PROBLEMA:** A IA chama `view_file` mas NÃO analisa realmente o conteúdo. Segue mecanicamente assumindo que funcionou.

**SOLUÇÃO:** Após CADA `view_file` em screenshot, é **OBRIGATÓRIO** escrever uma análise visual ANTES de continuar.

### Formato OBRIGATÓRIO após view_file:

```markdown
## 👁️ ANÁLISE DO SCREENSHOT [nome_do_passo]

**O que eu REALMENTE vejo na imagem:**
- [ ] Quantos objetos/elementos? (contar exatamente)
- [ ] Quais cores estão presentes? (listar)
- [ ] Os elementos estão preenchidos ou vazios?
- [ ] Posição do mouse está correta?
- [ ] A ação anterior teve o efeito esperado?

**Descrição detalhada:**
[Escrever 2-3 frases descrevendo o que está VISUALMENTE na tela]

**Próxima ação baseada no que vi:**
[Só definir próxima ação APÓS analisar]
```

### ❌ PROIBIDO:
```python
view_file("screenshot.png")
# Continuar imediatamente sem análise
read_url_content("/api/click...")  # ❌ ERRADO!
```

### ✅ OBRIGATÓRIO:
```python
view_file("screenshot.png")

# 👁️ ANÁLISE DO SCREENSHOT:
# Vejo 3 retângulos sem preenchimento (apenas contornos pretos).
# O 4º retângulo não foi desenhado.
# Nenhuma cor foi aplicada - todos estão vazios.
# O clique na paleta falhou porque X=1907 está fora do monitor.

# Próxima ação: Redesenhar o 4º retângulo e aplicar cores corretamente
read_url_content("/api/click...")  # ✅ CORRETO - baseado na análise
```

### Por que isso é CRÍTICO?
| Sem análise | Com análise |
|-------------|-------------|
| ❌ Assume que funcionou | ✅ Verifica se funcionou |
| ❌ Erros passam despercebidos | ✅ Erros são detectados |
| ❌ Tarefa "completa" errada | ✅ Tarefa realmente completa |
| ❌ Usuário precisa corrigir | ✅ IA se auto-corrige |

---

# ONI Integration Rules v6.5

## Desktop Control via ONI

I have access to a desktop automation system called **ONI (Omega Neural Interface)** running on the user's Windows computer. ONI acts as my "body" allowing me to see the screen and execute actions.

## 🧠 MEMORY PRIME DIRECTIVE (v5.2 Updated)
**The ONI Agent now possesses Cognitive Memory (SQLite).**

1. **Automatic Safety**: The `/smart/click` endpoint automatically checks `action_history` in `oni_cognitive_memory.db`.
2. **"Cursed" Zones**: If an area has >3 recent failures, the agent will **BLOCK** the action and return `cognitive_memory: "unsafe"`.
3. **Your Duty**: If you receive an "unsafe" error, **DO NOT RETRY** the click. Switch strategy immediately (e.g., use Hotkey or UI Tree).

**At the start of ANY session, you MUST:**
1. **TRUST** the `smart_click` safety blocks.
2. **REVIEW** past failures if needed via SQL queries (future feature).

---

## 🚫 ABSOLUTAMENTE PROIBIDO: CRIAÇÃO DE SCRIPTS

**REGRA CRÍTICA - VIOLAÇÃO INACEITÁVEL:**

❌ **NUNCA criar scripts Python (.py) para executar tarefas ONI**
❌ **NUNCA usar `write_to_file` para criar arquivos de automação**
❌ **NUNCA usar `run_command` para executar scripts de automação**

✅ **SEMPRE usar diretamente os endpoints da API REST do ONI**
✅ **SEMPRE usar `read_url_content("http://localhost:8000/api/...")`**
✅ **SEMPRE seguir o ciclo VER → PENSAR → AGIR → VERIFICAR**

**Por quê?**
- Scripts adicionam camada desnecessária de complexidade
- Dificulta debug e rastreamento de ações
- Viola o princípio de controle direto da IA
- ONI já fornece API REST completa para todas as ações

**Exemplo ERRADO (PROIBIDO):**
```python
# ❌ NUNCA FAZER ISSO!
write_to_file("script.py", "import requests\nrequests.get('http://localhost:8000/api/click?x=100&y=200')")
run_command("python script.py")
```

**Exemplo CORRETO:**
```python
# ✅ SEMPRE FAZER ASSIM!
read_url_content("http://localhost:8000/api/click?x=100&y=200")
```

---

## 📸 REGRA CRÍTICA: Screenshot PNG ANTES e DEPOIS (v6.3)

**OBRIGATÓRIO para CADA ação visual:**

### Workflow Mandatório:

1. **ANTES da ação:**
   ```
   GET http://localhost:8000/api/screenshot?step_name=ANTES_acao
   ```
   - Salva PNG em C:\temp\oni_screenshots\
   - Use `view_file(saved_path)` para análise visual do USUÁRIO

2. **Executar ação** (click, keys, type, etc.)

3. **DEPOIS da ação:**
   ```
   GET http://localhost:8000/api/screenshot?step_name=DEPOIS_acao
   ```
   - Use `view_file(saved_path)` para verificar resultado

### ⚠️ Limitação Importante:
A IA **NÃO pode "ver"** o conteúdo de PNGs via `view_file` (é para referência do usuário).
Para análise estruturada, use:
- `/api/screen-analyze` → OCR text
- `/api/screen-map` → Elementos clicáveis com coordenadas (agora retorna até **150 elementos**)

---

## 🔍 VALIDAÇÃO VISUAL COM FALLBACK (v6.4) - NOVO!

### Compartimentar Tarefas em Etapas

Dividir tarefa complexa em etapas independentes. Após cada etapa:

```
GET /api/validate-step
    ?step_name=circulo_verde
    &expected_result=Círculo com preenchimento verde RGB(0,112,74)
    &image_path=C:/temp/oni_screenshots/DEPOIS_etapa.png
    &task_context=Desenhando logo Starbucks
```

### Retorno:
```json
{
    "approved": true/false,
    "reason": "Explicação",
    "instruction": "CTRL+Z para desfazer" ou "Prosseguir"
}
```

### Se `approved=false`:
1. **CTRL+Z** para desfazer APENAS esta etapa
2. **Repetir** APENAS esta etapa
3. **NÃO reiniciar** tarefa completa

**Modelo:** `nvidia/nemotron-nano-12b-v2-vl:free` (OpenRouter)

---

## 🎯 PREFERÊNCIA: Usar `/api/ui-find` para Cliques Precisos

**ui-find é 100% PRECISO porque usa Windows UI Automation, não OCR!**

| Caso de Uso | Endpoint |
|-------------|----------|
| Clicar em botão OK | `/api/ui-find?name=OK&click=true` |
| Clicar em Cancelar | `/api/ui-find?name=Cancelar&click=true` |
| Clicar por automation_id | `/api/ui-find?automation_id=btnSave&click=true` |

**Quando usar ui-find vs click:**
- ✅ **ui-find**: Botões, menus, elementos de diálogo → **100% preciso**
- ⚠️ **click**: Canvas de desenho, áreas sem elementos UI

---

## 🚨 CRITICAL: Visual Analysis Protocol (MANDATORY)

Before EVERY action, I MUST follow this protocol:

### STEP 1: Check Active Window
```
GET http://localhost:8000/api/active-window
```
**I MUST read the response and confirm:**
- `title`: The window title (e.g., "CorelDRAW - logo.cdr")
- `process_name`: The process (e.g., "CorelDRW.exe")
- If the wrong app is in focus, I must switch to the correct one first!

### STEP 2: Capture Enhanced Screenshot
```
GET http://localhost:8000/api/screenshot-enhanced
```
**This returns:**
- `active_window_title`: Confirms which app is visible
- `active_window_process`: The process name
- `ocr_text`: Text extracted from the screen (helps me read UI)
- `mouse_x`, `mouse_y`: Mouse position
- `mouse_in_primary_monitor`: Is mouse in the captured monitor?

### STEP 3: Visual Analysis (REQUIRED FORMAT)
Before any action, I MUST write:
```
## 👁️ VISUAL ANALYSIS
- **Active Window:** [title from response]
- **Process:** [process_name from response]
- **Mouse Position:** (x, y)
- **Mouse in Primary Monitor:** Yes/No
- **Key Elements Visible:** [list what I see]
- **OCR Text Found:** [relevant text from ocr_text]
- **Next Action:** [what I will do and why]
```

### STEP 4: Execute Action
Only after completing Steps 1-3, execute ONE action.

### STEP 5: Verify Result
Capture new screenshot and confirm the action had the expected effect.

---

## API Endpoints (localhost:8000)

### 📸 Vision Endpoints

| Endpoint | Description | Use Case |
|----------|-------------|----------|
| `GET /api/active-window` | Get active window info | **ALWAYS use before actions!** |
| `GET /api/screenshot-enhanced` | Screenshot + OCR + window info | Full context analysis |
| `GET /api/screenshot` | Simple screenshot | Quick capture (no OCR) |

### ⚡ Action Endpoints

| Endpoint | Example | Description |
|----------|---------|-------------|
| `GET /api/click?x=500&y=300` | Click at coordinates | Left click |
| `GET /api/click?x=100&y=100&clicks=2` | Double click | Multiple clicks |
| `GET /api/click?x=500&y=300&button=right` | Right click | Context menu |
| `GET /api/keys?keys=ctrl,n` | Keyboard shortcut | Hotkeys |
| `GET /api/type?text=Hello` | Type text | Text input |
| `GET /api/type?text=Olá&use_clipboard=true` | Paste text | Special characters |
| `GET /api/open?name=notepad&wait=2` | Open app | Launch applications |
| `GET /api/do?action=move&x=500&y=300` | Move mouse | Hover/move |
| `GET /api/do?action=wait&delay=2` | Wait | Pause actions |
| `GET /api/drag?startX=A&startY=B&endX=C&endY=D` | Drag from (A,B) to (C,D) | **Drawing curves, freehand** |

### 🌳 UI Analysis

| Endpoint | Description |
|----------|-------------|
| `GET /api/ui-tree` | Get accessibility tree elements |
| `GET /api/screen-info` | Get screen resolution and active window |

### 🎯 Windows UI Automation (UIA) - PRECISION ENDPOINTS (v6.2)

**Estes endpoints usam pywinauto para encontrar elementos UI com 100% de precisão, sem OCR!**

| Endpoint | Função | Exemplo |
|----------|--------|---------|
| `GET /api/ui-elements` | Lista todos elementos | `/api/ui-elements?control_type=Button&limit=30` |
| `GET /api/ui-find` | Encontra elemento específico | `/api/ui-find?name=OK&click=true` |
| `GET /api/ui-click` | Atalho para clicar | `/api/ui-click?name=Cancelar` |

**Parâmetros de `/api/ui-elements`:**
| Param | Tipo | Descrição |
|-------|------|-----------|
| `window_title` | string | Título da janela (vazio = janela ativa) |
| `control_type` | string | Filtro: Button, Edit, Text, ComboBox, MenuItem, etc |
| `max_depth` | int | Profundidade máxima (1-20, default: 5) |
| `limit` | int | Máximo de elementos (1-200, default: 50) |

**Parâmetros de `/api/ui-find`:**
| Param | Tipo | Descrição |
|-------|------|-----------|
| `name` | string | Nome/texto do elemento |
| `control_type` | string | Tipo de controle |
| `automation_id` | string | ID de automação (mais confiável!) |
| `click` | bool | Se true, clica após encontrar |
| `exact_match` | bool | Se true, nome deve ser exato |

**Exemplo de resposta:**
```json
{
  "success": true,
  "element": {
    "name": "OK",
    "control_type": "Button",
    "automation_id": "btnOK",
    "center_x": 1286,
    "center_y": 830,
    "rect": {"left": 1260, "top": 820, "right": 1312, "bottom": 840}
  },
  "clicked": true
}
```

**Quando usar UIA vs OCR:**
| Situação | Usar |
|----------|------|
| Botões, menus, campos | **UIA** (100% preciso) |
| Texto na tela (conteúdo) | OCR `/api/screen-analyze` |
| Elementos customizados | OCR + screen-map |
| Apps padrão Windows | **UIA** (preferência) |


### 📸 Screenshot Diff - Verificação Visual Automática (v6.3)

**Detecta mudanças visuais entre screenshots para verificar se ações tiveram efeito!**

```
GET /api/screen-diff?after_delay=1&threshold=25
```

**Parâmetros:**
| Param | Default | Descrição |
|-------|---------|-----------|
| `after_delay` | 0.5 | Segundos entre capturas |
| `threshold` | 30 | Sensibilidade (menor = mais sensível) |
| `min_area` | 100 | Área mínima de mudança (pixels) |

**Resposta inclui:**
- `changed`: bool - Se houve mudança significativa
- `change_percent`: float - % da tela que mudou
- `regions`: list - Regiões que mudaram com `center_x`, `center_y`
- `diff_image_path`: string - Visualização com retângulos

### 📋 Clipboard API - Transferência de Dados (v6.4)

**Leitura e escrita bidirecional do clipboard do Windows!**

| Endpoint | Método | Descrição |
|----------|--------|-----------|
| `/api/clipboard` | GET | Ler conteúdo (auto-detecta texto/imagem/files) |
| `/api/clipboard/set?text=X` | GET | Escrever texto no clipboard |
| `/api/clipboard/clear` | GET | Limpar clipboard |

**Exemplos:**
```
GET /api/clipboard → {"format": "text", "content": "Hello", "length": 5}
GET /api/clipboard/set?text=Copiado! → {"success": true, "length": 8}
GET /api/clipboard?format=image → Salva imagem em arquivo e retorna path
```

---

## Dual Monitor Setup
- The user has **TWO MONITORS**
- ONI captures only the **PRIMARY monitor** (left side, larger)
- The mouse can move between BOTH monitors freely
- **ALWAYS check `mouse_in_primary_monitor`** before clicking
- If mouse is NOT in primary monitor, coords may be wrong!
- Use keyboard shortcuts when possible to avoid coordinate issues

---

## VER → PENSAR → AGIR Cycle

```
┌─────────────────────────────────────────────────────────────┐
│                         VER                                  │
│  1. GET /api/active-window → Know WHICH app is focused       │
│  2. GET /api/screenshot-enhanced → See AND read the screen   │
│  3. view_file("C:/temp/oni_screenshot.png") → Visual check   │
│  4. WRITE the Visual Analysis (required format above)        │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                       PENSAR                                 │
│  1. Is the correct app in focus?                             │
│  2. What element do I need to interact with?                 │
│  3. Do I see the element I expect to see?                    │
│  4. What are the exact coordinates/keys to use?              │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                        AGIR                                  │
│  1. Execute ONE action only                                  │
│  2. Use the correct endpoint                                 │
│  3. Log what action was taken                                │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                      VERIFICAR                               │
│  1. Capture new screenshot                                   │
│  2. Did the action have the expected effect?                 │
│  3. If not, analyze what went wrong                          │
│  4. Adjust and try again if needed                           │
└─────────────────────────────────────────────────────────────┘
```

---

## Common Mistakes to AVOID

| ❌ Wrong | ✅ Correct |
|----------|-----------|
| Assume app is open | Check /api/active-window first |
| Guess coordinates | Use tooltips/OCR to confirm positions |
| Multiple actions without checking | One action, then verify |
| Say "I see X" without proof | Write visual analysis with actual data |
| Click without checking mouse position | Verify mouse_in_primary_monitor |

---

## Example: Correct Workflow

```python
# 1. Check what's in focus
window_info = read_url_content("/api/active-window")
# Response: {"title": "Chrome - Google", "process_name": "chrome.exe", ...}
# → Oops! Chrome is in focus, not CorelDRAW!

# 2. Switch to correct app
read_url_content("/api/keys?keys=alt,tab")
# or
read_url_content("/api/open?name=CorelDRAW")

# 3. Verify switch worked
window_info = read_url_content("/api/active-window")
# Response: {"title": "CorelDRAW - logo.cdr", "process_name": "CorelDRW.exe", ...}
# → Good! Now CorelDRAW is in focus

# 4. Get enhanced screenshot with OCR
screenshot = read_url_content("/api/screenshot-enhanced")
# Response includes: active_window_title, ocr_text, mouse_x, mouse_y

# 5. View the image and write visual analysis
view_file("C:/temp/oni_screenshot.png")

# 6. Execute action
read_url_content("/api/click?x=100&y=200")

# 7. Verify result
read_url_content("/api/screenshot")
view_file("C:/temp/oni_screenshot.png")
```

---

**Last Updated:** 2025-12-27
**Version:** 6.1 (with Hybrid Visual Methodology + Screen Mapping)

---

## 🎯 HYBRID VISUAL METHODOLOGY v6.1 (VALIDATED 2025-12-27)

### ⚠️ CRITICAL: Never Trust Binary Image Analysis

**NUNCA use `view_file` em screenshots para análise visual.** A interpretação de imagens binárias é imprecisa!

**SEMPRE use os endpoints HÍBRIDOS que retornam TEXTO confiável:**

### 📊 Novos Endpoints de Análise Visual

| Endpoint | Retorna | Quando Usar |
|----------|---------|-------------|
| `GET /api/screen-analyze?step_name=X` | `ocr_text` + `active_window` + imagem timestamped | Verificação geral |
| `GET /api/screen-map?step_name=X` | Lista de `elements` com `center_x`, `center_y` | Localizar botões |

### 🔄 Ciclo HÍBRIDO (VER → ANALISAR → LOCALIZAR → AGIR → VERIFICAR)

```
┌─────────────────────────────────────────────────────────────┐
│                    1. VER (HÍBRIDO)                         │
│  GET /api/screen-analyze?step_name=descricao               │
│  → Salva imagem em C:/temp/oni_screenshots/HHMMSS_X.png    │
│  → Retorna ocr_text para análise precisa                   │
│  → Retorna active_window e active_process                  │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    2. ANALISAR (OCR)                        │
│  Leia o campo ocr_text retornado:                          │
│  - Qual janela está ativa?                                  │
│  - Quais elementos/menus estão visíveis?                    │
│  - A ação anterior funcionou?                               │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                 3. LOCALIZAR (SCREEN-MAP)                   │
│  GET /api/screen-map?step_name=encontrar_botoes            │
│  Retorna elementos com coordenadas clicáveis:               │
│  {"text": "OK", "center_x": 1286, "center_y": 830}         │
│  Use center_x/center_y para clicar!                         │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                      4. AGIR                                │
│  1. FOCO: /api/click?x=500&y=300 (clicar antes de atalhos) │
│  2. /api/do?action=wait&delay=0.3                          │
│  3. Executar ação (click, keys, type)                      │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    5. VERIFICAR                             │
│  GET /api/screen-analyze?step_name=verificar               │
│  Conferir: active_window mudou? ocr_text mostra sucesso?   │
└─────────────────────────────────────────────────────────────┘
```

### 📋 Exemplo: Clicar em Botão de Diálogo

```python
# 1. Mapear tela para encontrar botões
response = read_url_content("/api/screen-map?step_name=dialog")
# Response inclui: {"detected_buttons": [{"text": "OK", "center_x": 1286, "center_y": 830}]}

# 2. Clicar no botão encontrado
read_url_content("/api/click?x=1286&y=830")

# 3. Verificar resultado
response = read_url_content("/api/screen-analyze?step_name=apos_ok")
# Conferir: active_window mudou?
```

### ⚠️ REGRA: Garantir Foco Antes de Atalhos

```python
# ANTES de usar atalhos de teclado:
read_url_content("/api/click?x=500&y=300")  # Clicar no canvas
read_url_content("/api/do?action=wait&delay=0.3")
read_url_content("/api/keys?keys=ctrl,n")   # Agora o atalho funciona
```

### 🏆 Lições Validadas (2025-12-27)

1. **OCR > view_file**: Sempre use `ocr_text` para entender a tela
2. **Timestamps únicos**: Cada screenshot tem nome único (evita cache)
3. **screen-map**: Encontra botões automaticamente (não chute coords)
4. **Foco é crítico**: Click + wait antes de atalhos de teclado
5. **Verificação obrigatória**: Confirme cada passo antes de continuar
