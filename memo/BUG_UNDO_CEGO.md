# 🐛 BUG: Ações de Reversão Cegas (Undo Sem Verificação)

## Data: 2025-12-28

## Categoria
**Automação Geral** - Aplicável a qualquer software

---

## Sintoma
Após uma ação falhar, a IA executa múltiplas reversões (CTRL+Z, Voltar, etc.) sem verificar estado intermediário, desfazendo ações válidas anteriores.

## Causa Raiz
1. **IA não consegue ver conteúdo de imagens** via `view_file`
2. **Falsa confiança** - IA assume que elementos existem sem verificar
3. **Reversão em lote** - Múltiplos undos sem checagem entre eles

---

## ❌ PADRÃO ERRADO (NUNCA FAZER)

```python
# Validação falhou
undo()  # 1
undo()  # 2  
undo()  # 3
# → Desfez ações válidas sem perceber!
```

---

## ✅ PADRÃO CORRETO (SEMPRE SEGUIR)

```python
# Validação falhou

# 1. DESFAZER APENAS UMA AÇÃO
undo()

# 2. OBRIGATÓRIO: Verificar estado ATUAL
estado = verificar_estado()  # screen-map, OCR

# 3. ANALISAR dados estruturados (NÃO imagens)
# - Elemento base ainda existe?
# - Qual é o estado atual?

# 4. SÓ ENTÃO decidir próximo passo
```

---

## Regras Universais

| Regra | Descrição |
|-------|-----------|
| **1-UNDO-1-CHECK** | A cada undo, verificar estado antes do próximo |
| **DADOS > IMAGENS** | Confiar em OCR/elementos, não em screenshots |
| **ESTADO CONHECIDO** | Nunca agir em estado desconhecido |
| **MÍNIMA REVERSÃO** | Desfazer só o necessário |

---

## Prevenção

1. **NUNCA** assumir que elementos existem sem verificar dados
2. **SEMPRE** screen-map/screen-analyze após qualquer undo
3. **LEMBRAR**: view_file em PNG retorna metadados, NÃO conteúdo visual

---

## Interpretação de Resultados de Validação

Quando modelo de validação retorna `approved=false`:

### 1. Analisar a RAZÃO primeiro
```python
if "UI" in reason or "barra" in reason or "ícone" in reason:
    # Falso negativo - ignorar e continuar
    pass
elif "vazio" in reason or "sem preenchimento" in reason:
    # Problema real - corrigir COM CUIDADO
    undo_uma_vez()
    verificar_estado()
    tentar_metodo_diferente()
```

### 2. Nunca agir cegamente
- Ler o campo `reason` ANTES de decidir
- Se razão menciona elementos de UI → provavelmente falso negativo
- Se razão descreve problema real no conteúdo → corrigir com 1-UNDO-1-CHECK
