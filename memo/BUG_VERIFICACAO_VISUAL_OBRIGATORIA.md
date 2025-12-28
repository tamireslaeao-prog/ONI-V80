# ONI - BUG CRÍTICO: Verificação Visual Obrigatória

## ❌ ERRO COMETIDO (2025-12-28)

**Contexto:** Tentativa de desenhar logo Starbucks verde, mas círculo ficou VERMELHO.

**Causa Raiz:** IA usou apenas `/api/screen-analyze` (OCR) e NÃO visualizou o screenshot real.

### O Problema:

```
/api/screen-analyze → retorna "ocr_text" (apenas TEXTO lido)
                    → NÃO retorna informações sobre CORES
                    → IA ignorou o "saved_path" da imagem
                    → IA ASSUMIU que a cor estava correta
```

---

## ✅ CORREÇÃO OBRIGATÓRIA

### Após QUALQUER ação visual importante, SEMPRE:

```python
# 1. Capturar screenshot
response = /api/screenshot?step_name=verificar_cor

# 2. OBRIGATÓRIO: OLHAR a imagem com view_file
view_file(response["saved_path"])

# 3. SÓ ENTÃO decidir próximo passo baseado no que VIU
```

### Quando usar view_file OBRIGATORIAMENTE:

| Situação | Ação Obrigatória |
|----------|------------------|
| Após aplicar cor/preenchimento | `view_file` no screenshot |
| Após desenhar forma | `view_file` no screenshot |
| Após qualquer diálogo de propriedades | `view_file` no screenshot |
| Quando verificar posição de elementos | `view_file` no screenshot |

---

## 🚫 PROIBIÇÕES ABSOLUTAS

1. **NUNCA pedir ao usuário para verificar** - processo é 100% AUTÔNOMO
2. **NUNCA assumir que ação funcionou** sem verificação visual
3. **NUNCA confiar apenas em OCR** para verificar elementos visuais (cores, formas)

---

## 📊 Limitações do OCR

| OCR Detecta | OCR NÃO Detecta |
|-------------|-----------------|
| Texto na tela | Cores |
| Números | Formas preenchidas |
| Labels/botões | Gradientes |
| Menus | Posição exata de elementos gráficos |

---

## 🔧 Fluxo Corrigido

```
AÇÃO (ex: aplicar cor)
    ↓
CAPTURAR: /api/screenshot?step_name=X
    ↓
VISUALIZAR: view_file(saved_path)  ← OBRIGATÓRIO!
    ↓
ANALISAR: O que eu VER na imagem?
    ↓
DECIDIR: Funcionou? Precisa corrigir?
```

---

**Data:** 2025-12-28
**Erro:** Círculo vermelho ao invés de verde
**Status:** DOCUMENTADO - Regra de verificação visual adicionada
