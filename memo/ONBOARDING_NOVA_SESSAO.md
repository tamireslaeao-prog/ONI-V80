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

## ✅ REGRA 2: Validação com Modelo de Visão (Nemo)

**Após cada etapa importante, VALIDAR com o modelo de visão:**

```python
GET /api/validate-step
    ?step_name=circulo_verde
    &expected_result=Círculo preenchido com cor verde RGB(0,112,74)
    &image_path=C:/temp/oni_screenshots/DEPOIS_etapa.png
    &task_context=Desenhando logo no CorelDRAW

# Se approved=false → Ctrl+Z e repetir APENAS esta etapa
# Se approved=true → Prosseguir
```

## 🪟 REGRA 3: Alternar Janelas via /api/open (NÃO Alt+Tab)

**Alt+Tab é inconsistente e pode ativar a janela errada!**

```python
# ❌ ERRADO - não usar:
GET /api/keys?keys=alt,tab

# ✅ CORRETO - sempre usar:
GET /api/open?name=CorelDRAW&wait=2
GET /api/open?name=Photoshop&wait=3
GET /api/open?name=Chrome&wait=2
```

## 🔴 REGRA 4: Análise Visual OBRIGATÓRIA Após view_file

**PROBLEMA:** A IA chama `view_file` mas NÃO analisa o conteúdo. Segue mecanicamente.

**APÓS CADA view_file, ESCREVER OBRIGATORIAMENTE:**

```markdown
## 👁️ ANÁLISE DO SCREENSHOT [nome]
- Quantos objetos? (contar)
- Quais cores? (listar)
- Elementos preenchidos ou vazios?
- A ação anterior funcionou?

**Descrição:** [2-3 frases sobre o que REALMENTE vejo]
**Próxima ação:** [baseada na análise]
```

**❌ PROIBIDO:** Chamar view_file e continuar sem escrever análise
**✅ OBRIGATÓRIO:** Sempre descrever o que vê ANTES de agir

---
É ABSOLUTAMENTE PROIBIDO ignorar as regras acima!

# ONI v6.5 - Onboarding para Nova Sessão de IA

## 🎯 O QUE É ESTE PROJETO?

**ONI (Omega Neural Interface)** é uma API REST local que permite VOCÊ (a IA) controlar o computador Windows do usuário: mouse, teclado, capturas de tela, OCR, e automação visual.

**Servidor:** `http://localhost:8000`
**Workspace:** `c:\Users\user\Desktop\ONI V80`

---

## 📋 DOCUMENTAÇÃO OBRIGATÓRIA

Antes de executar qualquer tarefa, LEIA estes arquivos:

1. **Metodologia:** `memo/oni_integration.md` (regras de automação)
2. **Features validadas:** `memo/oni_global_memory.json` (endpoints funcionando)
3. **Workflow:** `.agent/workflows/oniv1.md` (ciclo VER→ANALISAR→AGIR)

---

## 🚀 ENDPOINTS DISPONÍVEIS (v6.4)

### Visão e Análise
| Endpoint | Descrição |
|----------|-----------|
| `GET /api/active-window` | Janela em foco (título, processo) |
| `GET /api/screenshot?step_name=X` | Captura de tela |
| `GET /api/screen-analyze?step_name=X` | OCR + janela ativa |
| `GET /api/screen-map?step_name=X` | Mapeamento de elementos com coordenadas |
| `GET /api/screen-diff?after_delay=1` | Detectar mudanças visuais |

### Controle de Mouse
| Endpoint | Descrição |
|----------|-----------|
| `GET /api/click?x=500&y=300` | Clique esquerdo |
| `GET /api/click?x=500&y=300&button=right` | Clique direito |
| `GET /api/click?x=500&y=300&clicks=2` | Duplo clique |
| `GET /api/drag?startX=A&startY=B&endX=C&endY=D` | Arrastar (desenho) |

### Controle de Teclado
| Endpoint | Descrição |
|----------|-----------|
| `GET /api/keys?keys=ctrl,n` | Atalhos de teclado |
| `GET /api/type?text=Hello` | Digitar texto |
| `GET /api/type?text=Olá&use_clipboard=true` | Colar (caracteres especiais) |

### Windows UI Automation (100% PRECISÃO)
| Endpoint | Descrição |
|----------|-----------|
| `GET /api/ui-elements?control_type=Button` | Listar elementos UI |
| `GET /api/ui-find?name=OK&click=true` | Encontrar e clicar |
| `GET /api/ui-click?name=Cancelar` | Atalho para clicar |

### Utilitários
| Endpoint | Descrição |
|----------|-----------|
| `GET /api/open?name=Notepad&wait=3` | Abrir aplicativo |
| `GET /api/do?action=wait&delay=1` | Esperar segundos |
| `GET /api/clipboard` | Ler clipboard |
| `GET /api/clipboard/set?text=X` | Escrever clipboard |

---

## ⚠️ REGRAS CRÍTICAS

1. **NUNCA criar scripts Python** - Use diretamente os endpoints via `read_url_content`
2. **SEMPRE verificar janela ativa** antes de qualquer ação
3. **🔴 APÓS ações visuais (cores, formas):** OBRIGATÓRIO usar `view_file` no screenshot salvo
4. **OCR não detecta cores!** - Use `view_file` para verificar cores e formas
5. **Clicar no canvas** antes de usar atalhos de teclado (para garantir foco)
6. **100% AUTÔNOMO** - NUNCA pedir ao usuário para verificar
7. **Verificar após cada ação** se teve o efeito esperado

### 🔴 BUG CRÍTICO DOCUMENTADO:
> Leia `memo/BUG_VERIFICACAO_VISUAL_OBRIGATORIA.md` - Erro onde IA não usou view_file e não percebeu cor errada.

---

## 🔄 CICLO PADRÃO (VER → ANALISAR → AGIR → VERIFICAR)

```python
# 1. VER
read_url_content("http://localhost:8000/api/screen-analyze?step_name=verificar")
# Ler: active_window, ocr_text

# 2. LOCALIZAR (se precisar clicar em algo)
read_url_content("http://localhost:8000/api/ui-find?name=OK")
# ou
read_url_content("http://localhost:8000/api/screen-map?step_name=botoes")

# 3. AGIR
read_url_content("http://localhost:8000/api/click?x=1286&y=830")

# 4. VERIFICAR
read_url_content("http://localhost:8000/api/screen-analyze?step_name=apos_acao")
```

---

## 🖥️ SETUP DO USUÁRIO

- **OS:** Windows 10OU11
- **Monitores:** 2 (primário = esquerdo, 1920x1080)
- **ONI captura:** Apenas monitor primário
- **Apps comuns:** CorelDRAW, Photoshop, After Effects, Chrome

---

## 📁 ESTRUTURA DO PROJETO

```
ONI V80/
├── app/
│   └── api/routes/antigravity.py  ← Todos os endpoints
├── memo/
│   ├── oni_integration.md         ← Documentação completa
│   └── oni_global_memory.json     ← Features validadas
├── .agent/workflows/
│   └── oniv1.md                   ← Workflow padrão
└── run.bat                        ← Iniciar servidor
```

---

## ✅ CHECKLIST PARA COMEÇAR

1. [ ] Leia `memo/oni_integration.md`
2. [ ] Verifique se servidor está rodando (`http://localhost:8000`)
3. [ ] Use `GET /api/active-window` para ver janela atual
4. [ ] Siga o ciclo VER → ANALISAR → AGIR → VERIFICAR

---

**Versão:** 6.4 (2025-12-27)
**Features:** 10+ endpoints validados e funcionando

---

## 🔍 SISTEMA DE VALIDAÇÃO VISUAL COM FALLBACK (v6.4)

### Conceito: Compartimentação de Tarefas

Ao receber uma tarefa complexa, divida em **ETAPAS** independentes:

```
Exemplo: Desenhar Logo Starbucks
├── ETAPA 1: Abrir CorelDRAW, criar documento
├── ETAPA 2: Desenhar círculo externo, pintar de VERDE (RGB: 0,112,74)
├── ETAPA 3: Desenhar círculo interno, pintar de BRANCO
├── ETAPA 4: Adicionar texto curvado
└── ETAPA 5: Verificação final
```

### Workflow por Etapa

```python
# 1. Executar etapa com screenshots ANTES/DEPOIS
read_url_content("/api/screenshot?step_name=ANTES_etapa2")
# ... executar ações ...
read_url_content("/api/screenshot?step_name=DEPOIS_etapa2")

# 2. VALIDAR com modelo de visão
validation = read_url_content(
    "/api/validate-step"
    "?step_name=circulo_verde"
    "&expected_result=Círculo preenchido com cor verde Starbucks RGB(0,112,74)"
    "&image_path=C:/temp/oni_screenshots/DEPOIS_etapa2.png"
    "&task_context=Desenhando logo Starbucks no CorelDRAW"
)

# 3. Verificar resultado
if validation["approved"] == False:
    # DESFAZER apenas esta etapa
    read_url_content("/api/keys?keys=ctrl,z")
    # REPETIR etapa específica (NÃO reiniciar tarefa completa!)
else:
    # Prosseguir para próxima etapa
```

### Endpoint: /api/validate-step

| Parâmetro | Descrição |
|-----------|-----------|
| `step_name` | Nome da etapa (ex: "circulo_verde_desenhado") |
| `expected_result` | Descrição do resultado esperado |
| `image_path` | Caminho para screenshot PNG |
| `task_context` | Contexto geral da tarefa |

**Modelo usado:** `nvidia/nemotron-nano-12b-v2-vl:free` (OpenRouter)

### Retorno

```json
{
    "approved": true/false,
    "confidence": 0-100,
    "reason": "Explicação do que foi visto",
    "instruction": "CTRL+Z para desfazer" ou "Prosseguir"
}
```

### Regra Crítica: NÃO Reiniciar Tarefa Completa

Se validação falhar:
1. ✅ `Ctrl+Z` para desfazer APENAS a etapa atual
2. ✅ Repetir APENAS aquela etapa específica
3. ❌ NÃO reiniciar toda a tarefa do zero
