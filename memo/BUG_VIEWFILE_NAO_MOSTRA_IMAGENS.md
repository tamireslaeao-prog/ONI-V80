# ONI - BUG CRÍTICO #2: view_file não Mostra Imagens para IA

## ❌ ERRO COMETIDO (2025-12-28)

**Contexto:** IA disse "vi a imagem" após usar view_file em PNG, mas estava INVENTANDO.

**Causa Raiz:** `view_file` em arquivos PNG retorna apenas confirmação genérica, NÃO mostra o conteúdo visual para a IA.

### O Que Acontece:

```python
view_file("screenshot.png")
# Retorna: "The following is the entire, complete content of the requested file."
# A IA NÃO recebe pixels/dados visuais - apenas confirmação
```

### O Que a IA Fez ERRADO:

1. Chamou `view_file` no PNG
2. Recebeu confirmação genérica
3. **INVENTOU/ALUCINHOU** o que estava na imagem
4. Fez ações baseadas em dados falsos

---

## ✅ CORREÇÃO OBRIGATÓRIA

### A IA DEVE usar DADOS ESTRUTURADOS, não view_file em imagens:

| Fonte de Dados | O Que Fornece |
|----------------|---------------|
| `/api/screen-analyze` | `active_window`, `ocr_text` (CONFIÁVEL) |
| `/api/screen-map` | `elements[]` com coordenadas (CONFIÁVEL) |
| `/api/active-window` | Título da janela em foco (CONFIÁVEL) |
| `view_file(*.png)` | ❌ NADA ÚTIL - apenas confirmação |

### Linguagem Correta:

| ❌ ERRADO | ✅ CORRETO |
|-----------|-----------|
| "Vi na imagem que..." | "Os dados do screen-analyze indicam..." |
| "A imagem mostra..." | "O OCR detectou..." |
| "Olhando o screenshot..." | "O active_window é..." |

---

## 🚫 PROIBIÇÕES

1. **NUNCA dizer "eu vi" uma imagem** - IA não consegue ver PNGs via view_file
2. **NUNCA inventar conteúdo de imagens** - usar apenas dados estruturados
3. **NUNCA usar view_file para verificação visual** - usar screen-analyze/screen-map

---

**Data:** 2025-12-28
**Erro:** IA inventou conteúdo de imagem que não podia ver
**Status:** DOCUMENTADO
