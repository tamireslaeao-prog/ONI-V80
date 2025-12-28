"""
ONI v2.0 - Complete Windows & Application Routines
ALL routines from windows_routines_expanded.json and advanced_automation_routines.json
"""
import asyncio
from typing import Any
import structlog

logger = structlog.get_logger()


class WindowsRoutines:
    """Complete routines for Windows, CorelDRAW, and Photoshop."""
    
    def __init__(self, actuation: Any):
        self._actuation = actuation
        self._keyboard = actuation.keyboard if actuation else None
        self._mouse = actuation.mouse if actuation else None
    
    # =========================================================================
    # APPLICATION MANAGEMENT
    # =========================================================================
    
    async def open_app(self, app_name: str, wait_time: float = 2.0) -> bool:
        """
        Abrir programa - usa o registry para apps conhecidos, senão usa Start Menu.
        """
        if not self._keyboard:
            return False
        
        try:
            # Try to get direct path from registry
            from app.agent.app_registry import get_app_path, is_system_tool
            
            app_path = get_app_path(app_name)
            
            if app_path and not is_system_tool(app_name):
                # Launch directly via Win+R with full path
                logger.info("routine_open_app_direct", app=app_name, path=app_path)
                await self._keyboard.hotkey("win", "r")
                await asyncio.sleep(0.4)
                await self._keyboard.type_text(f'"{app_path}"')
                await asyncio.sleep(0.2)
                await self._keyboard.hotkey("enter")
                await asyncio.sleep(wait_time)
                return True
            elif app_path and is_system_tool(app_name):
                # System tool - run command directly
                logger.info("routine_open_app_system", app=app_name, cmd=app_path)
                await self._keyboard.hotkey("win", "r")
                await asyncio.sleep(0.4)
                await self._keyboard.type_text(app_path)
                await asyncio.sleep(0.2)
                await self._keyboard.hotkey("enter")
                await asyncio.sleep(wait_time)
                return True
            else:
                # Not in registry - use Start Menu search
                logger.info("routine_open_app_search", app=app_name)
                await self._keyboard.hotkey("win")
                await asyncio.sleep(0.8)
                await self._keyboard.type_text(app_name)
                await asyncio.sleep(0.5)
                await self._keyboard.hotkey("enter")
                await asyncio.sleep(wait_time)
                return True
                
        except ImportError:
            # Registry not available - fallback to Start Menu
            await self._keyboard.hotkey("win")
            await asyncio.sleep(0.8)
            await self._keyboard.type_text(app_name)
            await asyncio.sleep(0.5)
            await self._keyboard.hotkey("enter")
            await asyncio.sleep(wait_time)
            logger.info("routine_open_app_fallback", app=app_name)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="open_app", error=str(e))
            return False
    
    async def run_command(self, command: str) -> bool:
        """Executar comando via Win+R"""
        if not self._keyboard:
            return False
        try:
            await self._keyboard.hotkey("win", "r")
            await asyncio.sleep(0.5)
            await self._keyboard.type_text(command)
            await asyncio.sleep(0.1)
            await self._keyboard.hotkey("enter")
            await asyncio.sleep(1.0)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="run_command", error=str(e))
            return False
    
    async def close_window(self) -> bool:
        """Fechar janela ativa (Alt+F4)"""
        return await self.press_keys("alt", "F4")
    
    async def minimize_window(self) -> bool:
        """Minimizar janela (Win+Down)"""
        return await self.press_keys("win", "down")
    
    async def maximize_window(self) -> bool:
        """Maximizar janela (Win+Up)"""
        return await self.press_keys("win", "up")
    
    async def restore_window(self) -> bool:
        """Restaurar janela maximizada (Win+Down)"""
        return await self.press_keys("win", "down")
    
    async def snap_left(self) -> bool:
        """Organizar janela à esquerda (Win+Left)"""
        return await self.press_keys("win", "left")
    
    async def snap_right(self) -> bool:
        """Organizar janela à direita (Win+Right)"""
        return await self.press_keys("win", "right")
    
    async def switch_window(self) -> bool:
        """Alternar entre janelas (Alt+Tab)"""
        return await self.press_keys("alt", "tab")
    
    async def show_desktop(self) -> bool:
        """Mostrar/Ocultar área de trabalho (Win+D)"""
        return await self.press_keys("win", "d")
    
    async def task_view(self) -> bool:
        """Visão de tarefas (Win+Tab)"""
        return await self.press_keys("win", "tab")
    
    # =========================================================================
    # DOCUMENT OPERATIONS
    # =========================================================================
    
    async def new_document(self) -> bool:
        """Criar novo documento (Ctrl+N)"""
        return await self.press_keys("ctrl", "n")
    
    async def open_file(self) -> bool:
        """Abrir arquivo (Ctrl+O)"""
        return await self.press_keys("ctrl", "o")
    
    async def save(self) -> bool:
        """Salvar documento (Ctrl+S)"""
        return await self.press_keys("ctrl", "s")
    
    async def save_as(self) -> bool:
        """Salvar como (Ctrl+Shift+S)"""
        return await self.press_keys("ctrl", "shift", "s")
    
    async def print_doc(self) -> bool:
        """Imprimir (Ctrl+P)"""
        return await self.press_keys("ctrl", "p")
    
    async def close_tab(self) -> bool:
        """Fechar aba (Ctrl+W ou Ctrl+F4)"""
        return await self.press_keys("ctrl", "w")
    
    async def new_tab(self) -> bool:
        """Nova aba (Ctrl+T)"""
        return await self.press_keys("ctrl", "t")
    
    async def reopen_tab(self) -> bool:
        """Reabrir última aba fechada (Ctrl+Shift+T)"""
        return await self.press_keys("ctrl", "shift", "t")
    
    async def next_tab(self) -> bool:
        """Próxima aba (Ctrl+Tab ou Ctrl+PageDown)"""
        return await self.press_keys("ctrl", "tab")
    
    async def prev_tab(self) -> bool:
        """Aba anterior (Ctrl+Shift+Tab ou Ctrl+PageUp)"""
        return await self.press_keys("ctrl", "shift", "tab")
    
    # =========================================================================
    # EDIT OPERATIONS
    # =========================================================================
    
    async def select_all(self) -> bool:
        """Selecionar tudo (Ctrl+A)"""
        return await self.press_keys("ctrl", "a")
    
    async def copy(self) -> bool:
        """Copiar (Ctrl+C)"""
        return await self.press_keys("ctrl", "c")
    
    async def paste(self) -> bool:
        """Colar (Ctrl+V)"""
        return await self.press_keys("ctrl", "v")
    
    async def paste_plain(self) -> bool:
        """Colar sem formatação (Ctrl+Shift+V)"""
        return await self.press_keys("ctrl", "shift", "v")
    
    async def cut(self) -> bool:
        """Recortar (Ctrl+X)"""
        return await self.press_keys("ctrl", "x")
    
    async def undo(self) -> bool:
        """Desfazer (Ctrl+Z)"""
        return await self.press_keys("ctrl", "z")
    
    async def redo(self) -> bool:
        """Refazer (Ctrl+Y)"""
        return await self.press_keys("ctrl", "y")
    
    async def redo_alt(self) -> bool:
        """Refazer alternativo (Ctrl+Shift+Z)"""
        return await self.press_keys("ctrl", "shift", "z")
    
    async def find(self) -> bool:
        """Localizar (Ctrl+F)"""
        return await self.press_keys("ctrl", "f")
    
    async def replace(self) -> bool:
        """Localizar e substituir (Ctrl+H)"""
        return await self.press_keys("ctrl", "h")
    
    # =========================================================================
    # FILE EXPLORER
    # =========================================================================
    
    async def open_explorer(self, path: str = None) -> bool:
        """Abrir Explorador de Arquivos (Win+E)"""
        if path:
            return await self.run_command(f'explorer "{path}"')
        return await self.press_keys("win", "e")
    
    async def new_folder(self) -> bool:
        """Criar nova pasta (Ctrl+Shift+N)"""
        return await self.press_keys("ctrl", "shift", "n")
    
    async def rename(self) -> bool:
        """Renomear (F2)"""
        return await self.press_keys("F2")
    
    async def delete(self) -> bool:
        """Excluir para Lixeira (Delete)"""
        return await self.press_keys("delete")
    
    async def delete_permanent(self) -> bool:
        """Excluir permanentemente (Shift+Delete)"""
        return await self.press_keys("shift", "delete")
    
    async def refresh(self) -> bool:
        """Atualizar (F5)"""
        return await self.press_keys("F5")
    
    async def properties(self) -> bool:
        """Propriedades (Alt+Enter)"""
        return await self.press_keys("alt", "enter")
    
    async def address_bar(self) -> bool:
        """Barra de endereços (Alt+D ou Ctrl+L)"""
        return await self.press_keys("alt", "d")
    
    async def context_menu(self) -> bool:
        """Menu de contexto (Shift+F10)"""
        return await self.press_keys("shift", "F10")
    
    async def preview_pane(self) -> bool:
        """Painel de visualização (Alt+P)"""
        return await self.press_keys("alt", "p")
    
    async def details_pane(self) -> bool:
        """Painel de detalhes (Alt+Shift+P)"""
        return await self.press_keys("alt", "shift", "p")
    
    # =========================================================================
    # SYSTEM OPERATIONS
    # =========================================================================
    
    async def lock_screen(self) -> bool:
        """Bloquear computador (Win+L)"""
        return await self.press_keys("win", "l")
    
    async def task_manager(self) -> bool:
        """Gerenciador de Tarefas (Ctrl+Shift+Esc)"""
        return await self.press_keys("ctrl", "shift", "esc")
    
    async def settings(self) -> bool:
        """Configurações (Win+I)"""
        return await self.press_keys("win", "i")
    
    async def action_center(self) -> bool:
        """Central de Ações (Win+A)"""
        return await self.press_keys("win", "a")
    
    async def search(self) -> bool:
        """Busca do Windows (Win+S)"""
        return await self.press_keys("win", "s")
    
    async def screenshot_full(self) -> bool:
        """Captura tela inteira (Win+PrintScreen)"""
        return await self.press_keys("win", "printscreen")
    
    async def screenshot_area(self) -> bool:
        """Captura área específica (Win+Shift+S)"""
        return await self.press_keys("win", "shift", "s")
    
    async def screenshot_window(self) -> bool:
        """Captura janela ativa (Alt+PrintScreen)"""
        return await self.press_keys("alt", "printscreen")
    
    async def open_cmd(self) -> bool:
        """Abrir Prompt de Comando"""
        return await self.open_app("cmd")
    
    async def open_cmd_admin(self) -> bool:
        """Abrir CMD como Admin: Win → cmd → Ctrl+Shift+Enter"""
        if not self._keyboard:
            return False
        try:
            await self._keyboard.hotkey("win")
            await asyncio.sleep(0.5)
            await self._keyboard.type_text("cmd")
            await asyncio.sleep(0.3)
            await self._keyboard.hotkey("ctrl", "shift", "enter")
            await asyncio.sleep(1.0)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="open_cmd_admin", error=str(e))
            return False
    
    async def open_powershell(self) -> bool:
        """Abrir PowerShell"""
        return await self.open_app("powershell")
    
    async def open_regedit(self) -> bool:
        """Editor de Registro: Win+R → regedit"""
        return await self.run_command("regedit")
    
    async def open_services(self) -> bool:
        """Serviços do Windows: Win+R → services.msc"""
        return await self.run_command("services.msc")
    
    async def open_msinfo(self) -> bool:
        """Informações do Sistema: Win+R → msinfo32"""
        return await self.run_command("msinfo32")
    
    async def open_winver(self) -> bool:
        """Versão do Windows: Win+R → winver"""
        return await self.run_command("winver")
    
    async def open_steps_recorder(self) -> bool:
        """Gravador de Passos: Win+R → psr"""
        return await self.run_command("psr")
    
    async def clean_temp(self) -> bool:
        """Abrir pasta temp: Win+R → temp"""
        return await self.run_command("temp")
    
    async def clean_temp_user(self) -> bool:
        """Abrir pasta %temp%: Win+R → %temp%"""
        return await self.run_command("%temp%")
    
    # =========================================================================
    # ZOOM
    # =========================================================================
    
    async def zoom_in(self) -> bool:
        """Zoom in (Ctrl++)"""
        return await self.press_keys("ctrl", "plus")
    
    async def zoom_out(self) -> bool:
        """Zoom out (Ctrl+-)"""
        return await self.press_keys("ctrl", "minus")
    
    async def zoom_reset(self) -> bool:
        """Reset zoom (Ctrl+0)"""
        return await self.press_keys("ctrl", "0")
    
    # =========================================================================
    # CORELDRAW - BASIC TOOLS
    # =========================================================================
    
    async def corel_pick_tool(self) -> bool:
        """[CorelDRAW] Ferramenta Seleção (V ou Espaço)"""
        return await self.press_keys("v")
    
    async def corel_rectangle(self) -> bool:
        """[CorelDRAW] Retângulo (F6 ou R)"""
        return await self.press_keys("F6")
    
    async def corel_ellipse(self) -> bool:
        """[CorelDRAW] Elipse/Círculo (F7 ou E)"""
        return await self.press_keys("F7")
    
    async def corel_polygon(self) -> bool:
        """[CorelDRAW] Polígono (Y)"""
        return await self.press_keys("y")
    
    async def corel_star(self) -> bool:
        """[CorelDRAW] Estrela (A)"""
        return await self.press_keys("a")
    
    async def corel_text(self) -> bool:
        """[CorelDRAW] Texto (F8 ou T)"""
        return await self.press_keys("F8")
    
    async def corel_shape_tool(self) -> bool:
        """[CorelDRAW] Ferramenta Forma para edição de nós (F10)"""
        return await self.press_keys("F10")
    
    async def corel_bezier(self) -> bool:
        """[CorelDRAW] Ferramenta Bézier"""
        return await self.press_keys("F5")
    
    async def corel_freehand(self) -> bool:
        """[CorelDRAW] Mão livre (F5)"""
        return await self.press_keys("F5")
    
    # =========================================================================
    # CORELDRAW - OBJECT OPERATIONS
    # =========================================================================
    
    async def corel_convert_curves(self) -> bool:
        """[CorelDRAW] Converter em curvas (Ctrl+Q)"""
        return await self.press_keys("ctrl", "q")
    
    async def corel_group(self) -> bool:
        """[CorelDRAW] Agrupar objetos (Ctrl+G)"""
        return await self.press_keys("ctrl", "g")
    
    async def corel_ungroup(self) -> bool:
        """[CorelDRAW] Desagrupar objetos (Ctrl+U)"""
        return await self.press_keys("ctrl", "u")
    
    async def corel_duplicate(self) -> bool:
        """[CorelDRAW] Duplicar (Ctrl+D)"""
        return await self.press_keys("ctrl", "d")
    
    async def corel_clone(self) -> bool:
        """[CorelDRAW] Clonar"""
        return await self.press_keys("ctrl", "shift", "d")
    
    async def corel_combine(self) -> bool:
        """[CorelDRAW] Combinar/Weld (Ctrl+L)"""
        return await self.press_keys("ctrl", "l")
    
    async def corel_break_apart(self) -> bool:
        """[CorelDRAW] Quebrar objeto em partes (Ctrl+K)"""
        return await self.press_keys("ctrl", "k")
    
    async def corel_lock(self) -> bool:
        """[CorelDRAW] Bloquear objeto"""
        # Nota: Ctrl+L usado para Combine, lock é diferente
        return await self.press_keys("ctrl", "l")
    
    async def corel_unlock(self) -> bool:
        """[CorelDRAW] Desbloquear objeto"""
        return await self.press_keys("ctrl", "u")
    
    async def corel_outline_to_object(self) -> bool:
        """[CorelDRAW] Converter contorno em objeto (Ctrl+Shift+Q)"""
        return await self.press_keys("ctrl", "shift", "q")
    
    # =========================================================================
    # CORELDRAW - FILL & OUTLINE
    # =========================================================================
    
    async def corel_fill_uniform(self) -> bool:
        """[CorelDRAW] Preenchimento uniforme (Shift+F11)"""
        return await self.press_keys("shift", "F11")
    
    async def corel_fill_gradient(self) -> bool:
        """[CorelDRAW] Preenchimento gradiente (F11)"""
        return await self.press_keys("F11")
    
    async def corel_fill_interactive(self) -> bool:
        """[CorelDRAW] Preenchimento interativo (G)"""
        return await self.press_keys("g")
    
    async def corel_outline(self) -> bool:
        """[CorelDRAW] Diálogo de contorno (F12)"""
        return await self.press_keys("F12")
    
    async def corel_no_fill(self) -> bool:
        """[CorelDRAW] Remover preenchimento"""
        # Geralmente via paleta de cores
        pass
    
    async def corel_no_outline(self) -> bool:
        """[CorelDRAW] Remover contorno"""
        pass
    
    async def corel_copy_properties(self) -> bool:
        """[CorelDRAW] Copiar propriedades (Ctrl+Shift+A)"""
        return await self.press_keys("ctrl", "shift", "a")
    
    # =========================================================================
    # CORELDRAW - ORDER & ALIGNMENT
    # =========================================================================
    
    async def corel_bring_front(self) -> bool:
        """[CorelDRAW] Trazer para frente (Ctrl+PageUp)"""
        return await self.press_keys("ctrl", "pageup")
    
    async def corel_send_back(self) -> bool:
        """[CorelDRAW] Enviar para trás (Ctrl+PageDown)"""
        return await self.press_keys("ctrl", "pagedown")
    
    async def corel_bring_front_all(self) -> bool:
        """[CorelDRAW] Para primeiro plano (Shift+PageUp)"""
        return await self.press_keys("shift", "pageup")
    
    async def corel_send_back_all(self) -> bool:
        """[CorelDRAW] Para último plano (Shift+PageDown)"""
        return await self.press_keys("shift", "pagedown")
    
    async def corel_align_left(self) -> bool:
        """[CorelDRAW] Alinhar à esquerda (L)"""
        return await self.press_keys("l")
    
    async def corel_align_right(self) -> bool:
        """[CorelDRAW] Alinhar à direita (R)"""
        return await self.press_keys("r")
    
    async def corel_align_top(self) -> bool:
        """[CorelDRAW] Alinhar ao topo (T)"""
        return await self.press_keys("t")
    
    async def corel_align_bottom(self) -> bool:
        """[CorelDRAW] Alinhar à base (B)"""
        return await self.press_keys("b")
    
    async def corel_align_center_h(self) -> bool:
        """[CorelDRAW] Alinhar centro horizontal (E)"""
        return await self.press_keys("e")
    
    async def corel_align_center_v(self) -> bool:
        """[CorelDRAW] Alinhar centro vertical (C)"""
        return await self.press_keys("c")
    
    async def corel_distribute_h(self) -> bool:
        """[CorelDRAW] Distribuir horizontalmente (Shift+P)"""
        return await self.press_keys("shift", "p")
    
    async def corel_distribute_v(self) -> bool:
        """[CorelDRAW] Distribuir verticalmente (Shift+A)"""
        return await self.press_keys("shift", "a")
    
    # =========================================================================
    # CORELDRAW - NODE EDITING
    # =========================================================================
    
    async def corel_node_cusp(self) -> bool:
        """[CorelDRAW] Nó cúspide (C)"""
        return await self.press_keys("c")
    
    async def corel_node_smooth(self) -> bool:
        """[CorelDRAW] Nó curvo (S)"""
        return await self.press_keys("s")
    
    async def corel_node_symmetric(self) -> bool:
        """[CorelDRAW] Nó simétrico (Y)"""
        return await self.press_keys("y")
    
    async def corel_node_join(self) -> bool:
        """[CorelDRAW] Unir nós (J)"""
        return await self.press_keys("j")
    
    async def corel_node_break(self) -> bool:
        """[CorelDRAW] Quebrar curva no nó (B)"""
        return await self.press_keys("b")
    
    # =========================================================================
    # CORELDRAW - ZOOM & VIEW
    # =========================================================================
    
    async def corel_fit_page(self) -> bool:
        """[CorelDRAW] Ajustar página à janela (Shift+F4)"""
        return await self.press_keys("shift", "F4")
    
    async def corel_zoom_100(self) -> bool:
        """[CorelDRAW] Zoom 100% (F2)"""
        return await self.press_keys("F2")
    
    async def corel_zoom_selected(self) -> bool:
        """[CorelDRAW] Zoom na seleção (Shift+F2)"""
        return await self.press_keys("shift", "F2")
    
    async def corel_zoom_all(self) -> bool:
        """[CorelDRAW] Zoom em todos objetos (F4)"""
        return await self.press_keys("F4")
    
    # =========================================================================
    # CORELDRAW - EFFECTS
    # =========================================================================
    
    async def corel_envelope(self) -> bool:
        """[CorelDRAW] Envelope (Ctrl+F7)"""
        return await self.press_keys("ctrl", "F7")
    
    async def corel_blend(self) -> bool:
        """[CorelDRAW] Mistura/Blend (B para ferramenta)"""
        return await self.press_keys("b")
    
    async def corel_export(self) -> bool:
        """[CorelDRAW] Exportar (Ctrl+E)"""
        return await self.press_keys("ctrl", "e")
    
    async def corel_import(self) -> bool:
        """[CorelDRAW] Importar (Ctrl+I)"""
        return await self.press_keys("ctrl", "i")
    
    # =========================================================================
    # PHOTOSHOP - BASIC TOOLS
    # =========================================================================
    
    async def ps_move_tool(self) -> bool:
        """[Photoshop] Ferramenta Mover (V)"""
        return await self.press_keys("v")
    
    async def ps_marquee(self) -> bool:
        """[Photoshop] Seleção Retangular (M)"""
        return await self.press_keys("m")
    
    async def ps_lasso(self) -> bool:
        """[Photoshop] Laço (L)"""
        return await self.press_keys("l")
    
    async def ps_magic_wand(self) -> bool:
        """[Photoshop] Varinha Mágica (W)"""
        return await self.press_keys("w")
    
    async def ps_quick_selection(self) -> bool:
        """[Photoshop] Seleção Rápida (W)"""
        return await self.press_keys("w")
    
    async def ps_crop(self) -> bool:
        """[Photoshop] Recorte (C)"""
        return await self.press_keys("c")
    
    async def ps_eyedropper(self) -> bool:
        """[Photoshop] Conta-gotas (I)"""
        return await self.press_keys("i")
    
    async def ps_brush(self) -> bool:
        """[Photoshop] Pincel (B)"""
        return await self.press_keys("b")
    
    async def ps_pencil(self) -> bool:
        """[Photoshop] Lápis (B, ciclar)"""
        return await self.press_keys("b")
    
    async def ps_eraser(self) -> bool:
        """[Photoshop] Borracha (E)"""
        return await self.press_keys("e")
    
    async def ps_gradient(self) -> bool:
        """[Photoshop] Gradiente (G)"""
        return await self.press_keys("g")
    
    async def ps_paint_bucket(self) -> bool:
        """[Photoshop] Balde de tinta (G, ciclar)"""
        return await self.press_keys("g")
    
    async def ps_clone_stamp(self) -> bool:
        """[Photoshop] Carimbo (S)"""
        return await self.press_keys("s")
    
    async def ps_healing_brush(self) -> bool:
        """[Photoshop] Pincel de recuperação (J)"""
        return await self.press_keys("j")
    
    async def ps_spot_healing(self) -> bool:
        """[Photoshop] Correção de manchas (J)"""
        return await self.press_keys("j")
    
    async def ps_text(self) -> bool:
        """[Photoshop] Texto (T)"""
        return await self.press_keys("t")
    
    async def ps_pen(self) -> bool:
        """[Photoshop] Caneta (P)"""
        return await self.press_keys("p")
    
    async def ps_shape(self) -> bool:
        """[Photoshop] Forma (U)"""
        return await self.press_keys("u")
    
    async def ps_hand(self) -> bool:
        """[Photoshop] Mão (H) ou pressionar espaço"""
        return await self.press_keys("h")
    
    async def ps_zoom(self) -> bool:
        """[Photoshop] Zoom (Z)"""
        return await self.press_keys("z")
    
    async def ps_dodge(self) -> bool:
        """[Photoshop] Subexposição/Clarear (O)"""
        return await self.press_keys("o")
    
    async def ps_burn(self) -> bool:
        """[Photoshop] Superexposição/Escurecer (O, ciclar)"""
        return await self.press_keys("o")
    
    async def ps_sponge(self) -> bool:
        """[Photoshop] Esponja/Saturação (O, ciclar)"""
        return await self.press_keys("o")
    
    # =========================================================================
    # PHOTOSHOP - BRUSH ADJUSTMENTS
    # =========================================================================
    
    async def ps_brush_bigger(self) -> bool:
        """[Photoshop] Aumentar pincel (])"""
        return await self.press_keys("]")
    
    async def ps_brush_smaller(self) -> bool:
        """[Photoshop] Diminuir pincel ([)"""
        return await self.press_keys("[")
    
    async def ps_brush_harder(self) -> bool:
        """[Photoshop] Aumentar dureza (Shift+])"""
        return await self.press_keys("shift", "]")
    
    async def ps_brush_softer(self) -> bool:
        """[Photoshop] Diminuir dureza (Shift+[)"""
        return await self.press_keys("shift", "[")
    
    # =========================================================================
    # PHOTOSHOP - LAYERS
    # =========================================================================
    
    async def ps_new_layer(self) -> bool:
        """[Photoshop] Nova camada (Ctrl+Shift+N)"""
        return await self.press_keys("ctrl", "shift", "n")
    
    async def ps_duplicate_layer(self) -> bool:
        """[Photoshop] Duplicar camada (Ctrl+J)"""
        return await self.press_keys("ctrl", "j")
    
    async def ps_layer_via_copy(self) -> bool:
        """[Photoshop] Camada via copiar (Ctrl+J)"""
        return await self.press_keys("ctrl", "j")
    
    async def ps_layer_via_cut(self) -> bool:
        """[Photoshop] Camada via recortar (Ctrl+Shift+J)"""
        return await self.press_keys("ctrl", "shift", "j")
    
    async def ps_merge_down(self) -> bool:
        """[Photoshop] Mesclar com camada abaixo (Ctrl+E)"""
        return await self.press_keys("ctrl", "e")
    
    async def ps_merge_visible(self) -> bool:
        """[Photoshop] Mesclar camadas visíveis (Ctrl+Shift+E)"""
        return await self.press_keys("ctrl", "shift", "e")
    
    async def ps_stamp_visible(self) -> bool:
        """[Photoshop] Carimbar visível em nova camada (Ctrl+Alt+Shift+E)"""
        return await self.press_keys("ctrl", "alt", "shift", "e")
    
    async def ps_select_all_layers(self) -> bool:
        """[Photoshop] Selecionar todas camadas (Ctrl+Alt+A)"""
        return await self.press_keys("ctrl", "alt", "a")
    
    async def ps_lock_transparency(self) -> bool:
        """[Photoshop] Bloquear transparência (/)"""
        return await self.press_keys("/")
    
    # =========================================================================
    # PHOTOSHOP - SELECTION
    # =========================================================================
    
    async def ps_deselect(self) -> bool:
        """[Photoshop] Desselecionar (Ctrl+D)"""
        return await self.press_keys("ctrl", "d")
    
    async def ps_reselect(self) -> bool:
        """[Photoshop] Resselecionar (Ctrl+Shift+D)"""
        return await self.press_keys("ctrl", "shift", "d")
    
    async def ps_invert_selection(self) -> bool:
        """[Photoshop] Inverter seleção (Ctrl+Shift+I)"""
        return await self.press_keys("ctrl", "shift", "i")
    
    async def ps_feather(self) -> bool:
        """[Photoshop] Suavizar borda (Shift+F6)"""
        return await self.press_keys("shift", "F6")
    
    async def ps_select_and_mask(self) -> bool:
        """[Photoshop] Selecionar e Mascarar (Ctrl+Alt+R)"""
        return await self.press_keys("ctrl", "alt", "r")
    
    # =========================================================================
    # PHOTOSHOP - TRANSFORM
    # =========================================================================
    
    async def ps_free_transform(self) -> bool:
        """[Photoshop] Transformação livre (Ctrl+T)"""
        return await self.press_keys("ctrl", "t")
    
    async def ps_scale(self) -> bool:
        """[Photoshop] Escala - usar Free Transform"""
        return await self.press_keys("ctrl", "t")
    
    async def ps_rotate(self) -> bool:
        """[Photoshop] Rotação - usar Free Transform"""
        return await self.press_keys("ctrl", "t")
    
    # =========================================================================
    # PHOTOSHOP - ADJUSTMENTS
    # =========================================================================
    
    async def ps_levels(self) -> bool:
        """[Photoshop] Níveis (Ctrl+L)"""
        return await self.press_keys("ctrl", "l")
    
    async def ps_curves(self) -> bool:
        """[Photoshop] Curvas (Ctrl+M)"""
        return await self.press_keys("ctrl", "m")
    
    async def ps_hue_saturation(self) -> bool:
        """[Photoshop] Matiz/Saturação (Ctrl+U)"""
        return await self.press_keys("ctrl", "u")
    
    async def ps_desaturate(self) -> bool:
        """[Photoshop] Desaturar (Ctrl+Shift+U)"""
        return await self.press_keys("ctrl", "shift", "u")
    
    async def ps_invert(self) -> bool:
        """[Photoshop] Inverter cores (Ctrl+I)"""
        return await self.press_keys("ctrl", "i")
    
    async def ps_color_balance(self) -> bool:
        """[Photoshop] Equilíbrio de cores (Ctrl+B)"""
        return await self.press_keys("ctrl", "b")
    
    async def ps_brightness_contrast(self) -> bool:
        """[Photoshop] Brilho/Contraste"""
        # Via menu Image > Adjustments
        pass
    
    async def ps_auto_tone(self) -> bool:
        """[Photoshop] Tom automático (Ctrl+Shift+L)"""
        return await self.press_keys("ctrl", "shift", "l")
    
    async def ps_auto_contrast(self) -> bool:
        """[Photoshop] Contraste automático (Ctrl+Alt+Shift+L)"""
        return await self.press_keys("ctrl", "alt", "shift", "l")
    
    async def ps_auto_color(self) -> bool:
        """[Photoshop] Cor automática (Ctrl+Shift+B)"""
        return await self.press_keys("ctrl", "shift", "b")
    
    # =========================================================================
    # PHOTOSHOP - FILL & COLOR
    # =========================================================================
    
    async def ps_fill_foreground(self) -> bool:
        """[Photoshop] Preencher com cor de frente (Alt+Backspace)"""
        return await self.press_keys("alt", "backspace")
    
    async def ps_fill_background(self) -> bool:
        """[Photoshop] Preencher com cor de fundo (Ctrl+Backspace)"""
        return await self.press_keys("ctrl", "backspace")
    
    async def ps_fill_dialog(self) -> bool:
        """[Photoshop] Diálogo de preenchimento (Shift+F5)"""
        return await self.press_keys("shift", "F5")
    
    async def ps_swap_colors(self) -> bool:
        """[Photoshop] Trocar cores frente/fundo (X)"""
        return await self.press_keys("x")
    
    async def ps_default_colors(self) -> bool:
        """[Photoshop] Cores padrão preto/branco (D)"""
        return await self.press_keys("d")
    
    # =========================================================================
    # PHOTOSHOP - FILTERS
    # =========================================================================
    
    async def ps_repeat_filter(self) -> bool:
        """[Photoshop] Repetir último filtro (Ctrl+F)"""
        return await self.press_keys("ctrl", "f")
    
    async def ps_liquify(self) -> bool:
        """[Photoshop] Liquify (Ctrl+Shift+X)"""
        return await self.press_keys("ctrl", "shift", "x")
    
    async def ps_camera_raw(self) -> bool:
        """[Photoshop] Camera Raw Filter (Ctrl+Shift+A)"""
        return await self.press_keys("ctrl", "shift", "a")
    
    # =========================================================================
    # PHOTOSHOP - IMAGE SIZE
    # =========================================================================
    
    async def ps_image_size(self) -> bool:
        """[Photoshop] Tamanho da imagem (Ctrl+Alt+I)"""
        return await self.press_keys("ctrl", "alt", "i")
    
    async def ps_canvas_size(self) -> bool:
        """[Photoshop] Tamanho da tela (Ctrl+Alt+C)"""
        return await self.press_keys("ctrl", "alt", "c")
    
    # =========================================================================
    # PHOTOSHOP - VIEW
    # =========================================================================
    
    async def ps_rulers(self) -> bool:
        """[Photoshop] Réguas (Ctrl+R)"""
        return await self.press_keys("ctrl", "r")
    
    async def ps_guides(self) -> bool:
        """[Photoshop] Guias (Ctrl+;)"""
        return await self.press_keys("ctrl", ";")
    
    async def ps_grid(self) -> bool:
        """[Photoshop] Grade (Ctrl+')"""
        return await self.press_keys("ctrl", "'")
    
    async def ps_fullscreen(self) -> bool:
        """[Photoshop] Modo tela cheia (F para ciclar)"""
        return await self.press_keys("f")
    
    async def ps_fit_screen(self) -> bool:
        """[Photoshop] Ajustar à tela (Ctrl+0)"""
        return await self.press_keys("ctrl", "0")
    
    async def ps_actual_pixels(self) -> bool:
        """[Photoshop] Pixels reais 100% (Ctrl+1)"""
        return await self.press_keys("ctrl", "1")
    
    # =========================================================================
    # PHOTOSHOP - EXPORT
    # =========================================================================
    
    async def ps_save_for_web(self) -> bool:
        """[Photoshop] Salvar para web (Ctrl+Alt+Shift+S)"""
        return await self.press_keys("ctrl", "alt", "shift", "s")
    
    async def ps_quick_export_png(self) -> bool:
        """[Photoshop] Exportar rápido PNG (Ctrl+Alt+Shift+W)"""
        return await self.press_keys("ctrl", "alt", "shift", "w")
    
    # =========================================================================
    # PHOTOSHOP - ACTIONS
    # =========================================================================
    
    async def ps_actions_panel(self) -> bool:
        """[Photoshop] Painel Actions (Alt+F9)"""
        return await self.press_keys("alt", "F9")
    
    # =========================================================================
    # COMBINED OPERATIONS
    # =========================================================================
    
    async def calculator_operation(self, expression: str) -> bool:
        """Abrir calculadora e fazer cálculo"""
        try:
            await self.open_app("calculator", wait_time=1.5)
            await self._keyboard.type_text(expression)
            await asyncio.sleep(0.3)
            await self._keyboard.hotkey("enter")
            await asyncio.sleep(0.5)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="calculator", error=str(e))
            return False
    
    async def corel_draw_circle(self) -> bool:
        """[CorelDRAW] Preparar para desenhar círculo (F7)"""
        return await self.corel_ellipse()
    
    async def corel_draw_rectangle(self) -> bool:
        """[CorelDRAW] Preparar para desenhar retângulo (F6)"""
        return await self.corel_rectangle()
    
    # =========================================================================
    # HELPERS
    # =========================================================================
    
    async def type_text(self, text: str) -> bool:
        """Digitar texto"""
        if not self._keyboard:
            return False
        try:
            await self._keyboard.type_text(text)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="type_text", error=str(e))
            return False
    
    async def press_keys(self, *keys: str) -> bool:
        """Pressionar combinação de teclas"""
        if not self._keyboard:
            return False
        try:
            await self._keyboard.hotkey(*keys)
            await asyncio.sleep(0.3)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="hotkey", keys=keys, error=str(e))
            return False
    
    async def wait(self, seconds: float) -> bool:
        """Aguardar"""
        await asyncio.sleep(seconds)
        return True
    
    async def click(self, x: int, y: int) -> bool:
        """Clicar na posição"""
        if not self._mouse:
            return False
        try:
            await self._mouse.click(x, y)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="click", error=str(e))
            return False
    
    async def double_click(self, x: int, y: int) -> bool:
        """Duplo clique na posição"""
        if not self._mouse:
            return False
        try:
            await self._mouse.double_click(x, y)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="double_click", error=str(e))
            return False
    
    async def right_click(self, x: int, y: int) -> bool:
        """Clique direito na posição"""
        if not self._mouse:
            return False
        try:
            await self._mouse.right_click(x, y)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="right_click", error=str(e))
            return False
    
    async def drag(self, x1: int, y1: int, x2: int, y2: int, duration: float = 0.5) -> bool:
        """Arrastar de uma posição para outra"""
        if not self._mouse:
            return False
        try:
            await self._mouse.drag(x1, y1, x2, y2, duration=duration)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="drag", error=str(e))
            return False
    
    async def scroll(self, amount: int) -> bool:
        """Rolar (positivo = cima, negativo = baixo)"""
        if not self._mouse:
            return False
        try:
            await self._mouse.scroll(amount)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="scroll", error=str(e))
            return False
    
    async def key_down(self, key: str) -> bool:
        """Pressionar e segurar tecla"""
        if not self._keyboard:
            return False
        try:
            await self._keyboard.key_down(key)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="key_down", error=str(e))
            return False
    
    async def key_up(self, key: str) -> bool:
        """Soltar tecla"""
        if not self._keyboard:
            return False
        try:
            await self._keyboard.key_up(key)
            return True
        except Exception as e:
            logger.error("routine_failed", routine="key_up", error=str(e))
            return False


# Singleton
_routines: WindowsRoutines | None = None

def get_routines(actuation: Any = None) -> WindowsRoutines:
    global _routines
    if _routines is None and actuation is not None:
        _routines = WindowsRoutines(actuation)
    return _routines
