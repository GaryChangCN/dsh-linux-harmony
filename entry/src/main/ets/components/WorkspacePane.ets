// SPDX-License-Identifier: GPL-2.0-only
import { AppPalette, makePalette } from '../theme/Appearance';
import { FilePreview, WORKSPACE, fileSize, fileType, visibleFiles } from '../runtime/FileView';

@Component
export struct WorkspacePane {
  @StorageLink('appPalette') p: AppPalette = makePalette('blue', true);
  @Prop @Watch('filter') files: string[];
  @Prop busy: boolean;
  @Prop hint: string;
  @Prop operation: string;
  @Prop progress: number;
  @Prop wide: boolean;
  refresh: () => void = () => {};
  transfer: (name: string) => void = () => {};
  preview: (name: string) => Promise<FilePreview> = () => Promise.reject(new Error('文件通道不可用'));
  @State private query: string = '';
  @StorageLink('workspaceOrder') order: string = '名称升序';
  @State private results: string[] = [];
  @StorageLink('workspaceGrid') grid: boolean = false;
  @State private details: boolean = false;
  @State private selected: string = '';
  @State private content: FilePreview | undefined = undefined;
  @State private error: string = '';
  private request: number = 0;

  aboutToAppear(): void {
    this.filter();
  }

  aboutToDisappear(): void {
    this.request++;
  }

  private filter(): void {
    this.results = visibleFiles(this.files, this.query, this.order);
  }

  private sortBy(order: string): void {
    this.order = order;
    this.filter();
  }

  private async inspect(name: string): Promise<void> {
    if (this.busy && name) return;
    const ticket = ++this.request;
    this.selected = name;
    this.content = undefined;
    this.error = '';
    this.details = true;
    if (!name) return;
    try {
      const result = await this.preview(name);
      if (ticket === this.request) this.content = result;
    } catch (e) {
      if (ticket === this.request) this.error = (e as Error).message || '文件读取失败';
    }
  }

  private icon(name: string): Resource {
    switch (fileType(name)) {
      case '图片': return $r('sys.symbol.picture');
      case '视频': return $r('sys.symbol.film');
      case '音频': return $r('sys.symbol.music_note_list');
      case '压缩包': return $r('sys.symbol.doc_zipper');
      case '代码': return $r('sys.symbol.code');
      case '文本': return $r('sys.symbol.doc_plaintext');
      case '文档': return $r('sys.symbol.doc_text');
      default: return $r('sys.symbol.doc');
    }
  }

  @Builder
  tool(icon: Resource, label: string, run: () => void, enabled: boolean = true) {
    Button({ type: ButtonType.Normal }) {
      SymbolGlyph(icon).fontSize(20).fontColor([this.p.accent])
    }.width(40).height(40).padding(0).borderRadius(10).backgroundColor(Color.Transparent)
      .accessibilityText(label).enabled(enabled).onClick(run)
  }

  @Builder
  fileTools() {
    Row() {
      Text('默认工作区').fontSize(20).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
        .maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
      this.tool($r('sys.symbol.info_circle'), '工作区说明', () => this.inspect(''))
      Blank()
      this.tool($r('sys.symbol.arrow_clockwise'), '刷新文件', this.refresh, !this.busy)
      Button('导入', { type: ButtonType.Normal }).height(36).padding({ left: 14, right: 14 }).borderRadius(10)
        .fontSize(14).fontColor(this.p.onAccent).backgroundColor(this.p.accent)
        .enabled(!this.busy).accessibilityText('从手机导入文件').onClick(() => this.transfer(''))
    }.width('100%').height(52)
    Search({ value: this.query, placeholder: '搜索文件名' }).height(40).borderRadius(12)
      .searchIcon({ color: this.p.muted, size: 18 })
      .fontColor(this.p.foreground).placeholderColor(this.p.muted).backgroundColor(this.p.raised)
      .onChange((value: string) => { this.query = value; this.filter(); })
    Row() {
      Text(this.results.length + ' 个文件').fontSize(13).fontColor(this.p.muted)
      Blank()
      Button({ type: ButtonType.Normal }) {
        Row({ space: 5 }) {
          Text(this.order).fontSize(13).fontColor(this.p.secondary)
          SymbolGlyph($r('sys.symbol.sort')).fontSize(16).fontColor([this.p.secondary])
        }
      }.height(40).padding(8).backgroundColor(Color.Transparent).accessibilityText('排序，' + this.order)
        .bindMenu([
          { value: '名称升序', action: () => this.sortBy('名称升序') },
          { value: '名称降序', action: () => this.sortBy('名称降序') },
          { value: '类型', action: () => this.sortBy('类型') }
        ])
      this.tool(this.grid ? $r('sys.symbol.list_bullet') : $r('sys.symbol.square_grid_2x2'),
        this.grid ? '切换到列表' : '切换到网格', () => { this.grid = !this.grid; })
    }.width('100%').height(44)
  }

  @Builder
  fileRow(name: string) {
    Row({ space: 8 }) {
      Button({ type: ButtonType.Normal }) {
        Row({ space: 12 }) {
          Stack() {
            SymbolGlyph(this.icon(name)).fontSize(22).fontColor([this.p.accent])
          }.width(40).height(40).backgroundColor(this.p.selected).borderRadius(11)
          Column({ space: 3 }) {
            Text(name).fontSize(15).fontColor(this.p.foreground).width('100%').maxLines(2)
              .textOverflow({ overflow: TextOverflow.Ellipsis })
            Text(fileType(name)).fontSize(12).fontColor(this.p.muted).width('100%')
          }.layoutWeight(1)
        }.width('100%').padding({ top: 11, bottom: 11 })
      }.layoutWeight(1).padding(0).backgroundColor(Color.Transparent)
        .onClick(() => this.inspect(name)).accessibilityText('查看 ' + name)
      this.tool($r('sys.symbol.arrow_down_to_line'), '导出 ' + name, () => this.transfer(name))
    }.enabled(!this.busy).width('100%')
  }

  @Builder
  browser() {
    if (this.results.length === 0) {
      Column({ space: 12 }) {
        if (this.busy) {
          SymbolGlyph($r('sys.symbol.folder')).fontSize(42).fontColor([this.p.muted])
        } else {
          SymbolGlyph(this.query ? $r('sys.symbol.magnifyingglass') : $r('sys.symbol.folder'))
            .fontSize(42).fontColor([this.p.accent])
          Text(this.query ? '没有匹配的文件' : (this.hint ? '无法读取文件列表' : '工作区还没有文件'))
            .fontSize(17).fontColor(this.p.foreground)
          if (this.query) {
            Button('清除搜索').fontSize(14).backgroundColor(this.p.raised).fontColor(this.p.accent)
              .onClick(() => { this.query = ''; this.filter(); })
          } else if (!this.hint) {
            Text('点右上角「导入」，或在终端的默认目录创建文件。')
              .fontSize(13).lineHeight(20).fontColor(this.p.muted).textAlign(TextAlign.Center)
          }
        }
      }.layoutWeight(1).width('100%').justifyContent(FlexAlign.Center).padding(16)
    } else if (this.grid) {
      Grid() {
        ForEach(this.results, (name: string) => {
          GridItem() {
            Button({ type: ButtonType.Normal }) {
              Column({ space: 10 }) {
                SymbolGlyph(this.icon(name)).fontSize(32).fontColor([this.p.accent])
                Text(name).fontSize(13).lineHeight(18).height(36).maxLines(2).width('100%').textAlign(TextAlign.Center)
                  .fontColor(this.p.foreground).textOverflow({ overflow: TextOverflow.Ellipsis })
              }.width('100%').padding({ left: 6, right: 6 })
            }.width('100%').height(112).padding(0).borderRadius(12).backgroundColor(this.p.surface)
              .enabled(!this.busy).onClick(() => this.inspect(name))
          }.height(112)
        }, (name: string) => name)
      }.layoutWeight(1).width('100%').columnsTemplate(this.wide ? '1fr 1fr 1fr 1fr 1fr' : '1fr 1fr 1fr')
        .columnsGap(8).rowsGap(8)
    } else {
      List() {
        ForEach(this.results, (name: string) => {
          ListItem() { this.fileRow(name) }
        }, (name: string) => name)
      }.layoutWeight(1).width('100%').divider({ strokeWidth: 0.5, color: this.p.border, startMargin: 52 })
    }
  }

  @Builder
  inspector() {
    Column({ space: 12 }) {
      Row({ space: 10 }) {
        SymbolGlyph(this.selected ? this.icon(this.selected) : $r('sys.symbol.folder')).fontSize(23).fontColor([this.p.accent])
        Text(this.selected || '默认工作区').fontSize(18).fontWeight(FontWeight.Bold).fontColor(this.p.foreground)
          .maxLines(2).textOverflow({ overflow: TextOverflow.Ellipsis }).layoutWeight(1).copyOption(CopyOptions.LocalDevice)
        Button('完成').backgroundColor(Color.Transparent).fontColor(this.p.accent).fontSize(14).padding(8)
          .onClick(() => { this.details = false; })
      }.width('100%')
      Divider().color(this.p.border)
      Scroll() {
        Column({ space: 12 }) {
          Text(WORKSPACE + (this.selected ? '/' + this.selected : '')).fontSize(13).fontColor(this.p.muted)
            .width('100%').copyOption(CopyOptions.LocalDevice).wordBreak(WordBreak.BREAK_ALL)
          if (!this.selected) {
            Text('这里显示默认工作区的顶层普通文件，最多 200 个。隐藏文件、文件夹和符号链接不会显示。')
              .fontSize(15).lineHeight(23).fontColor(this.p.secondary)
            Text('导入和导出单个文件最大 32 MiB。导入不会覆盖同名文件。长按上方路径可复制。')
              .fontSize(15).lineHeight(23).fontColor(this.p.secondary)
          } else if (this.error) {
            Text(this.error).fontSize(14).fontColor(this.p.warning)
          } else if (!this.content) {
            LoadingProgress().width(22).height(22).color(this.p.accent)
          } else {
            Text(fileType(this.selected) + ' · ' + fileSize(this.content.size) +
              (this.content.truncated && !this.content.binary ? ' · 仅预览前 12 KiB' : ''))
              .fontSize(13).fontColor(this.p.accent)
            if (this.content.binary || !this.content.size) {
              Text(this.content.binary ? '无法预览文本，请导出后打开。' : '空文件').fontSize(14).fontColor(this.p.secondary)
            } else {
              Text(this.content.text).fontSize(14).lineHeight(21).fontFamily('monospace')
                .fontColor(this.p.foreground).width('100%').padding(12).borderRadius(10)
                .backgroundColor(this.p.canvas).copyOption(CopyOptions.LocalDevice)
            }
          }
        }.width('100%').alignItems(HorizontalAlign.Start)
      }.layoutWeight(1).width('100%').align(Alignment.TopStart)
      if (this.selected) {
        Button('导出到手机', { type: ButtonType.Normal }).width('100%').height(46).borderRadius(12)
          .fontColor(this.p.onAccent).backgroundColor(this.p.accent).enabled(!this.busy)
          .onClick(() => { this.details = false; this.transfer(this.selected); })
      }
    }.width('100%').height('100%').padding(18)
  }

  build() {
    Column() {
      this.fileTools()
      if (this.hint) {
        Text(this.hint).width('100%').fontSize(13).fontColor(this.p.warning).margin({ bottom: 8 })
      }
      if (this.busy && this.operation) {
        Row({ space: 8 }) {
          LoadingProgress().width(16).height(16).color(this.p.accent)
          Text(this.operation).layoutWeight(1).fontSize(13).fontColor(this.p.secondary)
            .maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
          if (this.progress >= 0) { Text(this.progress + '%').fontSize(13).fontColor(this.p.accent) }
        }.height(32).width('100%')
        if (this.progress >= 0) {
          Progress({ value: this.progress, total: 100 }).width('100%').color(this.p.accent)
        }
      }
      this.browser()
    }.width('100%').height('100%').constraintSize({ maxWidth: 840 }).padding({ left: 16, right: 16, bottom: 8 })
      .backgroundColor(this.p.background)
      .bindSheet($$this.details, this.inspector(), {
        height: this.selected ? '82%' : '50%', preferType: this.wide ? SheetType.SIDE : SheetType.BOTTOM,
        width: this.wide ? 440 : '100%', backgroundColor: this.p.surface, showClose: false, dragBar: false,
        onDisappear: () => { this.request++; this.content = undefined; }
      })
  }
}
