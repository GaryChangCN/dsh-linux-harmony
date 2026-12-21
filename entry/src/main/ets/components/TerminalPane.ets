// SPDX-License-Identifier: GPL-2.0-only
// Adapted from HarmoSail's UmlBoot terminal and session sheet.
import type { TerminalRun } from 'libharmosail.so';
import { AppPalette, makePalette } from '../theme/Appearance';
import { TerminalLine, splitTerminalLine, terminalInk, needsConfirmation } from '../input/TerminalLine';
import { TerminalSession, TerminalSessions } from '../input/TerminalSessions';

interface TerminalListItem {
  id: string;
  name: string;
  exited: boolean;
  unread: boolean;
}

@Component
export struct TerminalPane {
  @StorageLink('keyboardVisible') keyboard: boolean = false;
  @StorageLink('terminalKeysPinned') keysPinned: boolean = false;
  @StorageLink('terminalFontSize') terminalSize: number = 14;
  @StorageLink('appPalette') palette: AppPalette = makePalette('blue', true);
  notify: (message: string) => void = () => {};
  @Prop name: string;
  @Prop unread: boolean;
  @Prop inset: number;
  @Link @Watch('drawerChanged') terminalDrawer: boolean;
  @Require sessions: TerminalSessions;
  @State private shellOutput: TerminalLine = splitTerminalLine([]);
  @State private currentTerminal: string = '';
  @State private opening: boolean = false;
  @State private terminalExited: boolean = false;
  @State private terminalItems: TerminalListItem[] = [];
  @State private renameTerminal: string = '';
  @State private renameValue: string = '';
  @State private command: string = '';
  @State private editingLine: boolean = false;
  @State private following: boolean = true;
  private scroller: Scroller = new Scroller();
  private rendered?: TerminalLine;
  private restoreTimer: number = -1;

  aboutToAppear(): void {
    this.sessions.onScreenChange = () => this.refresh();
    this.refresh();
  }

  aboutToDisappear(): void {
    this.sessions.onScreenChange = undefined;
    clearTimeout(this.restoreTimer);
  }

  private drawerChanged(): void {
    if (!this.terminalDrawer) {
      this.renameTerminal = '';
      this.renameValue = '';
    }
  }

  private refresh(): void {
    const active = this.sessions.active();
    const id = active?.id ?? '';
    if (id !== this.currentTerminal) {
      this.currentTerminal = id;
      this.command = active?.draft ?? '';
      this.following = active?.following ?? true;
      const savedOffset = active?.offset ?? 0;
      clearTimeout(this.restoreTimer);
      this.restoreTimer = setTimeout(() => {
        if (active && this.currentTerminal === id) {
          if (this.following) this.scroller.scrollEdge(Edge.Bottom);
          else this.scroller.scrollTo({ xOffset: 0, yOffset: savedOffset, animation: false });
        }
      }, 0);
    }
    this.opening = this.sessions.isOpening();
    this.terminalExited = active?.exited ?? false;
    if (this.rendered !== active?.line) {
      this.rendered = active?.line;
      this.shellOutput = active?.line ?? splitTerminalLine([]);
    }
    const items = this.sessions.sessions;
    if (items.length !== this.terminalItems.length || items.some((item: TerminalSession, i: number) => {
      const old = this.terminalItems[i];
      return item.id !== old.id || item.name !== old.name || item.exited !== old.exited || item.unread !== old.unread;
    })) {
      this.terminalItems = items.map((item: TerminalSession): TerminalListItem => {
        return { id: item.id, name: item.name, exited: item.exited, unread: item.unread };
      });
    }
  }

  private draft(text: string): void {
    this.command = text;
    const session = this.sessions.active();
    if (session) session.draft = text;
  }

  private follow(value: boolean): void {
    this.following = value;
    const session = this.sessions.active();
    if (session) session.following = value;
    if (value) this.scroller.scrollEdge(Edge.Bottom);
  }

  private submit(ending: string = '\r', discard: boolean = false): void {
    const draft = discard ? '' : this.command;
    if (needsConfirmation(draft)) {
      const id = this.currentTerminal;
      this.getUIContext().showAlertDialog({
        title: '向「' + this.name + '」发送多行输入？',
        message: '换行可能让终端立即执行多条命令。',
        primaryButton: { value: '继续编辑', action: () => {} },
        secondaryButton: { value: '发送', action: () => {
          if (this.currentTerminal === id && this.sessions.active()?.id === id && this.command === draft) {
            this.writeInput(draft + ending);
          }
        } }
      });
      return;
    }
    this.writeInput(draft + ending);
  }

  private writeInput(input: string): void {
    if (this.sessions.send(input)) {
      this.draft('');
      this.follow(true);
    } else {
      this.notify('终端繁忙或输入过长，请分段重试');
    }
  }

  private reopen(): void {
    const session = this.sessions.active();
    if (!session?.exited) return;
    const replace = (): void => {
      this.sessions.close(session.id);
      this.sessions.create();
    };
    if (!session.draft) {
      replace();
      return;
    }
    this.getUIContext().showAlertDialog({
      title: '重新打开终端？', message: '此会话已退出，尚未执行的输入会丢失。',
      primaryButton: { value: '保留', action: () => {} },
      secondaryButton: { value: '重新打开', action: replace }
    });
  }

  @Builder
  terminalSessionsPanel() {
    Column() {
      Row() {
        Text('会话').fontSize(18).fontWeight(FontWeight.Bold).fontColor(this.palette.foreground)
        Blank()
        Button({ type: ButtonType.Normal }) {
          Row({ space: 4 }) {
            SymbolGlyph($r('sys.symbol.plus')).fontSize(15).fontColor([this.palette.accent]).accessibilityLevel('no')
            Text('新建').fontSize(14).fontWeight(FontWeight.Medium).fontColor(this.palette.accent)
          }.justifyContent(FlexAlign.Center).alignItems(VerticalAlign.Center)
        }.id('terminal-new').height(32).padding({ left: 10, right: 10, top: 0, bottom: 0 }).borderRadius(8)
          .backgroundColor(this.palette.raised).accessibilityText('新建终端')
          .enabled(this.terminalItems.length < 8 && !this.opening)
          .opacity(this.terminalItems.length < 8 && !this.opening ? 1 : 0.45)
          .onClick(() => { this.sessions.create(); this.terminalDrawer = false; })
        Button('完成', { type: ButtonType.Normal }).id('terminals-done').height(32)
          .padding({ left: 10, right: 10, top: 0, bottom: 0 }).margin({ left: 6 }).borderRadius(8)
          .fontSize(14).fontColor(this.palette.secondary).backgroundColor(Color.Transparent)
          .onClick(() => { this.terminalDrawer = false; })
      }.width('100%').alignItems(VerticalAlign.Center).padding({ left: 20, right: 12, top: 12, bottom: 12 })
      Divider().color(this.palette.border)
      Scroll() {
        Column({ space: 8 }) {
          ForEach(this.terminalItems, (item: TerminalListItem) => {
            Column({ space: 8 }) {
              Row({ space: 8 }) {
                Button() {
                  Row({ space: 8 }) {
                    Text(item.name).fontSize(16).fontWeight(FontWeight.Medium).fontColor(this.palette.foreground)
                      .layoutWeight(1).maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
                    if (item.exited) {
                      Text('已退出').fontSize(12).fontColor(this.palette.muted)
                    } else if (item.unread) {
                      Rect().width(7).height(7).radius(4).fill(this.palette.accent).accessibilityText('有新输出')
                    } else if (item.id === this.currentTerminal) {
                      SymbolGlyph($r('sys.symbol.checkmark')).fontSize(16).fontColor([this.palette.accent])
                    }
                  }.width('100%').height(40)
                }.id('terminal-select-' + item.id).layoutWeight(1).accessibilitySelected(item.id === this.currentTerminal)
                  .type(ButtonType.Normal).padding(0)
                  .backgroundColor(Color.Transparent).onClick(() => {
                    this.sessions.select(item.id); this.terminalDrawer = false;
                  })
                Button({ type: ButtonType.Normal }) {
                  SymbolGlyph($r('sys.symbol.more')).fontSize(19).fontColor([this.palette.secondary])
                }.id('terminal-actions-' + item.id).width(32).height(32).padding(0).borderRadius(8)
                  .responseRegion({ x: -4, y: -4, width: 40, height: 40 })
                  .backgroundColor(Color.Transparent).accessibilityText(item.name + '，更多操作').bindMenu([
                  { value: '重命名', action: () => { this.renameTerminal = item.id; this.renameValue = item.name; } },
                  { value: '关闭终端', action: () => { this.renameTerminal = ''; this.sessions.checkClose(item.id); } }
                ])
              }.width('100%')
              if (this.renameTerminal === item.id) {
                Row({ space: 8 }) {
                  TextInput({ text: this.renameValue }).id('terminal-rename-input').layoutWeight(1).maxLength(24)
                    .onChange((value: string) => { this.renameValue = value; })
                  Button('保存').id('terminal-rename-save').height(40).fontSize(14)
                    .fontColor(this.palette.onAccent).backgroundColor(this.palette.accent).enabled(this.renameValue.trim().length > 0)
                    .onClick(() => { this.sessions.rename(item.id, this.renameValue); this.renameTerminal = ''; })
                }
              }
            }.width('100%').padding({ left: 12, right: 8, top: 4, bottom: 4 }).borderRadius(12)
              .backgroundColor(item.id === this.currentTerminal ? this.palette.selected : this.palette.raised)
          }, (item: TerminalListItem) => JSON.stringify(item))
        }.width('100%').padding({ left: 16, right: 16, top: 12, bottom: 12 })
          .alignItems(HorizontalAlign.Start).justifyContent(FlexAlign.Start)
      }.id('terminal-session-list').layoutWeight(1).width('100%').align(Alignment.TopStart)
    }.id('terminal-session-panel').width('100%').height('100%')
      .alignItems(HorizontalAlign.Start).justifyContent(FlexAlign.Start)
  }

  @Builder
  terminalSpans(history: boolean) {
    ForEach(history ? this.shellOutput.history : this.shellOutput.line, (run: TerminalRun) => {
      Span(run.text)
        .fontColor(run.foreground < 0 ? this.palette.foreground :
          (0xff000000 + terminalInk(run.foreground, run.background, this.palette.dark)))
        .fontWeight(run.bold ? FontWeight.Bold : FontWeight.Normal)
        .textBackgroundStyle({ color: run.background < 0 ? Color.Transparent : (0xff000000 + run.background) })
    }, (run: TerminalRun, index: number) => index.toString() + JSON.stringify(run))
  }

  @Builder
  screen() {
    Scroll(this.scroller) {
      Column() {
        Text() {
          this.terminalSpans(true)
        }.id('uml-console').fontFamily('monospace').fontSize(this.terminalSize).lineHeight(this.terminalSize * 1.5)
          .width('100%').fontColor(this.palette.foreground).copyOption(CopyOptions.LocalDevice)
          .height(this.shellOutput.hasHistory ? undefined : 0)
        Flex({ wrap: FlexWrap.Wrap, alignItems: ItemAlign.Start }) {
          Text() {
            this.terminalSpans(false)
          }.id('uml-prompt').fontFamily('monospace').fontSize(this.terminalSize).lineHeight(this.terminalSize * 1.5)
            .fontColor(this.palette.foreground).constraintSize({ maxWidth: '100%' }).copyOption(CopyOptions.LocalDevice)
          Stack({ alignContent: Alignment.TopStart }) {
            TextArea({ text: this.command }).id('uml-command')
              .width('100%').constraintSize({ minHeight: this.terminalSize * 1.5 }).maxLines(5)
              .padding(0).borderRadius(0).backgroundColor(Color.Transparent)
              .fontFamily('monospace').fontSize(this.terminalSize).lineHeight(this.terminalSize * 1.5)
              .fontColor(this.palette.foreground).caretColor(this.palette.accent).accessibilityText('终端输入')
              .enterKeyType(EnterKeyType.Go).enabled(!this.terminalExited)
              .onEditChange((editing: boolean) => { this.editingLine = editing; })
              .onChange((text: string) => { this.draft(text); })
              .onSubmit((_key: EnterKeyType, event: SubmitEvent) => {
                event.keepEditableState();
                this.submit();
              })
            if (!this.command && !this.editingLine && !this.terminalExited) {
              Rect().width(this.terminalSize / 2).height(this.terminalSize).margin({ top: this.terminalSize / 4 }).fill(this.palette.accent)
                .hitTestBehavior(HitTestMode.None).accessibilityLevel('no')
            }
          }.width(88).flexGrow(1)
        }.width('100%')
      }.width('100%').onSizeChange(() => {
        if (this.following) this.scroller.scrollEdge(Edge.Bottom);
      })
    }.id('uml-scrollback').width('100%').height('100%').align(Alignment.TopStart)
      .padding({ left: 9, right: 9, top: 6, bottom: 4 })
      .onClick(() => {
        if (this.following && !this.editingLine && !this.terminalExited) {
          this.getUIContext().getFocusController().requestFocus('uml-command');
        }
      })
      .onSizeChange(() => { if (this.following) this.scroller.scrollEdge(Edge.Bottom); })
      .onWillScroll((_x: number, dy: number, _state: ScrollState, source: ScrollSource) => {
        if (dy < 0 && source !== ScrollSource.SCROLLER && source !== ScrollSource.SCROLLER_ANIMATION) {
          this.follow(false);
        }
      })
      .onDidScroll((_x: number, dy: number) => {
        const session = this.sessions.active();
        if (session && !this.following) {
          session.offset = this.scroller.currentOffset().yOffset;
          if (dy > 0 && this.scroller.isAtEnd()) this.follow(true);
        }
      })
  }

  @Builder
  terminalKeyFace(label: string) {
    Text(label).fontSize(12).maxLines(1).minFontSize(10).maxFontSize(12).fontWeight(FontWeight.Medium).fontColor(this.palette.secondary)
      .width('100%').height(32).textAlign(TextAlign.Center).borderRadius(10)
      .backgroundColor(label === '↵' || label === '到底' ? this.palette.selected : this.palette.surface)
  }

  @Builder
  terminalKey(label: string, id: string, action: () => void) {
    Button({ type: ButtonType.Normal }) {
      this.terminalKeyFace(label)
    }.id(id).height(44).layoutWeight(label === 'Ctrl+C' ? 1.35 : 1).constraintSize({ maxWidth: 56 })
      .padding({ left: 2, right: 2 }).backgroundColor(Color.Transparent)
      .focusOnTouch(false).accessibilityText(label === '↵' ? '回车' : label).onClick(action)
  }

  @Builder
  terminalShortcuts() {
    Row() {
      Button({ type: ButtonType.Normal }) {
        this.terminalKeyFace('Ctrl')
      }.id('uml-control-keys').height(44).layoutWeight(1).constraintSize({ maxWidth: 52 })
        .padding({ left: 2, right: 2 }).backgroundColor(Color.Transparent).focusOnTouch(false).bindMenu([
          { value: 'Ctrl+A', action: () => this.submit('\x01') },
          { value: 'Ctrl+D', action: () => this.submit('\x04') },
          { value: 'Ctrl+E', action: () => this.submit('\x05') },
          { value: 'Ctrl+L', action: () => this.submit('\x0c') },
          { value: 'Ctrl+Z', action: () => this.submit('\x1a') },
          { value: '退格', action: () => this.submit('\x7f') },
          { value: 'Esc', action: () => this.submit('\x1b') }
        ])
      this.terminalKey('Ctrl+C', 'uml-interrupt', () => this.submit('\x03', true))
      ForEach(['Tab', '←', '↑', '↓', '→'], (key: string, index: number) => {
        this.terminalKey(key, 'uml-shortcut-' + index, () => {
          this.submit(['\t', '\x1b[D', '\x1b[A', '\x1b[B', '\x1b[C'][index]);
        })
      })
      if (this.following) {
        this.terminalKey('↵', 'uml-send', () => this.submit())
      } else {
        this.terminalKey('到底', 'uml-end', () => this.follow(true))
      }
    }.width('100%').justifyContent(FlexAlign.Center).padding({ left: 6, right: 6 })
  }

  build() {
    Column() {
      Row({ space: 4 }) {
        Button({ type: ButtonType.Capsule }) {
          Row({ space: 7 }) {
            SymbolGlyph($r('sys.symbol.rectangle_stack')).fontSize(18).fontColor([this.palette.accent])
            Text(this.name || '终端').fontWeight(FontWeight.Medium).fontSize(16).maxLines(1)
              .textOverflow({ overflow: TextOverflow.Ellipsis }).constraintSize({ maxWidth: this.following || this.keysPinned ? 136 : 96 })
              .fontColor(this.palette.foreground)
            if (this.unread) { Rect().width(7).height(7).radius(4).fill(this.palette.accent) }
            SymbolGlyph($r('sys.symbol.chevron_down')).fontSize(24).width(24).height(24).fontColor([this.palette.muted])
          }
        }.height(40).padding({ left: 8, right: 8 }).backgroundColor(Color.Transparent)
          .accessibilityText('切换终端会话，' + this.name)
          .onClick(() => { this.terminalDrawer = true; })
        Blank()
        if (!this.keyboard && this.currentTerminal && !this.terminalExited) {
          if (!this.following && !this.keysPinned) {
            Button({ type: ButtonType.Circle }) {
              SymbolGlyph($r('sys.symbol.arrow_down')).fontSize(18).fontColor([this.palette.accent])
            }.width(40).height(40).padding(0).backgroundColor(this.palette.selected)
              .accessibilityText('回到最新输出').onClick(() => this.follow(true))
          }
          Button({ type: ButtonType.Circle }) {
            SymbolGlyph(this.keysPinned ? $r('sys.symbol.keyboard_fill') : $r('sys.symbol.keyboard'))
              .fontSize(21).fontColor([this.palette.accent])
          }.width(40).height(40).padding(0).backgroundColor(this.keysPinned ? this.palette.selected : Color.Transparent)
            .accessibilityText(this.keysPinned ? '收起快捷键' : '展开快捷键').accessibilitySelected(this.keysPinned)
            .onClick(() => { this.keysPinned = !this.keysPinned; })
        }
        Button({ type: ButtonType.Circle }) {
          SymbolGlyph($r('sys.symbol.plus')).fontSize(19).fontColor([this.palette.accent])
        }.width(40).height(40).backgroundColor(Color.Transparent).accessibilityText('新建终端')
          .enabled(!this.opening && this.terminalItems.length < 8).onClick(() => this.sessions.create())
      }.width('100%').height(44).padding({ left: 4, right: 6 })
      if (!this.currentTerminal && this.opening) {
        Column({ space: 12 }) {
          LoadingProgress().width(22).height(22).color(this.palette.accent)
          Text('正在打开终端').fontSize(14).fontColor(this.palette.secondary)
        }.layoutWeight(1).width('100%').justifyContent(FlexAlign.Center)
      } else if (!this.currentTerminal) {
        Column({ space: 14 }) {
          Text('暂无终端').fontSize(18).fontColor(this.palette.secondary)
          Button('新建终端').fontColor(this.palette.onAccent).backgroundColor(this.palette.accent)
            .onClick(() => this.sessions.create())
        }.layoutWeight(1).width('100%').justifyContent(FlexAlign.Center)
      } else {
        Stack() { this.screen() }.layoutWeight(1).width('100%').backgroundColor(this.palette.canvas)
        if (this.terminalExited) {
          Row({ space: 12 }) {
            Text('终端已退出').fontSize(14).fontColor(this.palette.muted)
            Button('重新打开').fontSize(14).fontColor(this.palette.onAccent).backgroundColor(this.palette.accent)
              .onClick(() => this.reopen())
          }.height(48)
        } else if (this.keyboard || this.keysPinned) {
          this.terminalShortcuts()
        }
      }
    }.width('100%').height('100%').backgroundColor(this.palette.background)
      .padding({ bottom: this.inset })
      .bindSheet($$this.terminalDrawer, this.terminalSessionsPanel(), {
        preferType: SheetType.BOTTOM, width: '100%',
        height: this.terminalItems.length > 5 ? '65%' :
          122 + 56 * Math.max(1, this.terminalItems.length) + (this.renameTerminal ? 50 : 0),
        backgroundColor: this.palette.surface, showClose: false, dragBar: true
      })
  }
}
