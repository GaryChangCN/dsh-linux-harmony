// SPDX-License-Identifier: GPL-2.0-only
import { KeyCode } from '@kit.InputKit';
import { AppPalette, makePalette } from '../theme/Appearance';
export const sessionHeaderHeight: number = 40;

@Component
struct HeaderIcon {
  @StorageLink('appPalette') palette: AppPalette = makePalette('blue', true);
  sessions: boolean = false;
  controlId: string = '';
  @Prop description: string = '';
  activate: () => void = () => {};

  build() {
    Row() {
      if (this.sessions) {
        Column({ space: 3 }) {
          ForEach([0, 1, 2], (_line: number) => {
            Rect().width(18).height(2).radius(1).fill(this.palette.secondary)
          })
        }.accessibilityLevel('no')
      } else {
        SymbolGlyph($r('sys.symbol.gearshape')).fontSize(20).fontColor([this.palette.secondary])
          .accessibilityLevel('no')
      }
    }.id(this.controlId).width(40).height(32).justifyContent(FlexAlign.Center).alignItems(VerticalAlign.Center)
      .responseRegion({ x: 0, y: -6, width: 40, height: 44 }).borderRadius(8)
      .accessibilityLevel('yes').accessibilityRole(AccessibilityRoleType.BUTTON)
      .accessibilityText(this.description).focusable(true).onClick(this.activate)
      .onKeyEvent((event: KeyEvent) => {
        if (event.keyCode !== KeyCode.KEYCODE_ENTER && event.keyCode !== KeyCode.KEYCODE_SPACE) return false;
        if (event.type === KeyType.Down) this.activate();
        return true;
      })
  }
}

@Component
struct SessionSegment {
  @StorageLink('appPalette') palette: AppPalette = makePalette('blue', true);
  @Prop label: string;
  @Prop description: string;
  @Prop selected: boolean;
  controlId: string = '';
  segmentWidth: number = 44;
  activate: () => void = () => {};

  build() {
    Button({ type: ButtonType.Normal }) {
      Text(this.label).height(28).width('100%').textAlign(TextAlign.Center).fontSize(14).maxLines(1)
        .fontWeight(this.selected ? FontWeight.Bold : FontWeight.Medium)
        .fontColor(this.selected ? this.palette.selectedText : this.palette.muted)
        .borderRadius(7).backgroundColor(this.selected ? this.palette.selected : Color.Transparent)
    }.id(this.controlId).width(this.segmentWidth).height(36).padding({ left: 2, right: 2, top: 0, bottom: 0 }).borderRadius(8)
      .backgroundColor(Color.Transparent)
      .accessibilityText(this.description).accessibilitySelected(this.selected).onClick(this.activate)
  }
}

@Component
export struct SessionHeader {
  @StorageLink('appPalette') palette: AppPalette = makePalette('blue', true);
  @State availableWidth: number = 0;
  @Prop tab: number;
  @Prop status: string;
  @Prop ready: boolean;
  @Prop hasTerminals: boolean;
  @Prop unread: boolean;
  select: (tab: number) => void = () => {};
  openSettings: () => void = () => {};
  openTerminals: () => void = () => {};

  build() {
    Row({ space: 4 }) {
      if (this.availableWidth >= 600) {
        Image($r('app.media.mark')).width(24).height(24).fillColor(this.palette.accent)
        Text('DSH Linux').fontSize(17).fontWeight(FontWeight.Bold).fontColor(this.palette.foreground)
          .margin({ right: 12 })
      }
      if (this.tab === 2 && this.hasTerminals) {
        Stack({ alignContent: Alignment.TopEnd }) {
          HeaderIcon({ sessions: true, controlId: 'terminal-sessions', description: '终端会话，' + this.status +
            (this.unread ? '，有新输出' : ''), activate: this.openTerminals })
          if (this.unread) {
            Rect().width(6).height(6).radius(6).fill(this.palette.accent).margin({ right: 5, top: 3 })
              .hitTestBehavior(HitTestMode.None)
          }
        }
      }
      Stack() {
        Rect().width('100%').height(32).radius(9).fill(this.palette.surface).hitTestBehavior(HitTestMode.None)
        Row() {
          ForEach(['对话', '文件', '终端'], (label: string, id: number) => {
            SessionSegment({ label: label, description: label, controlId: 'tab-' + id, selected: this.tab === id,
              segmentWidth: 50, activate: () => this.select(id) })
          })
        }
      }.width(150).height(36)
      Text(this.status).layoutWeight(1).maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
        .textAlign(TextAlign.End).fontSize(12).fontColor(this.ready ? this.palette.accent : this.palette.warning)
        .onClick(() => {
          if (this.tab === 2 && this.hasTerminals) this.openTerminals();
          else this.openSettings();
        })
      HeaderIcon({ controlId: 'settings', description: '设置', activate: this.openSettings })
    }.height(sessionHeaderHeight).width('100%').padding({ left: 8, right: 4 })
      .backgroundColor(this.palette.background)
      .onSizeChange((_old: SizeOptions, next: SizeOptions) => { this.availableWidth = Number(next.width); })
  }
}
