// SPDX-License-Identifier: GPL-2.0-only
import { pasteboard } from '@kit.BasicServicesKit';
import { LengthMetrics } from '@kit.ArkUI';
import { AppPalette, makePalette } from '../theme/Appearance';
import { FilePreview, FileEntry, Folder, Place, WORKSPACE, HOME, PLACES, parentPath, childPath, pathBar, gridColumns,
  directoryPath, fileSummary, fileSize, entryType, fileType, visibleFiles } from '../runtime/FileView';

// Large guest directories should only instantiate rows inside the viewport.
class FileRows implements IDataSource {
  private rows: FileEntry[] = [];
  private listeners: DataChangeListener[] = [];

  totalCount(): number { return this.rows.length; }
  getData(index: number): FileEntry { return this.rows[index]; }

  registerDataChangeListener(listener: DataChangeListener): void {
    if (!this.listeners.includes(listener)) this.listeners.push(listener);
  }

  unregisterDataChangeListener(listener: DataChangeListener): void {
    this.listeners = this.listeners.filter((item: DataChangeListener) => item !== listener);
  }

  replace(rows: FileEntry[]): void {
    this.rows = rows;
    this.listeners.forEach((listener: DataChangeListener) => listener.onDataReloaded());
  }
}

@Component
export struct WorkspacePane {
  @StorageLink('appPalette') p: AppPalette = makePalette('blue', true);
  @Link @Watch('directoryChanged') folder: Folder;
  @Link @Watch('queryChanged') query: string;
  @Link @Watch('detailsChanged') details: boolean;
  @Prop inset: number;
  @Prop busy: boolean;
  @Prop hint: string;
  @Prop operation: string;
  @Prop progress: number;
  @Prop @Watch('updatePath') wide: boolean;
  @State private columns: number = 3;
  browse: (path: string, hidden: boolean) => void = () => {};
  notify: (message: string) => void = () => {};
  transfer: (name: string) => void = () => {};
  preview: (name: string) => Promise<FilePreview> = () => Promise.reject(new Error('文件通道不可用'));
  @State private crumbs: Place[] = [];
  @State private pathInput: string = '';
  @State private count: number = 0;
  private rows: FileRows = new FileRows();
  private pathScroll: Scroller = new Scroller();
  private list: Scroller = new Scroller();
  private tiles: Scroller = new Scroller();
  private lastPath: string = '';
  @StorageLink('workspaceOrder') order: string = '名称升序';
  @StorageLink('workspaceGrid') grid: boolean = false;
  @State private selected: string = '';
  @State private content: FilePreview | undefined = undefined;
  @State private error: string = '';
  private request: number = 0;

  aboutToAppear(): void {
    this.directoryChanged();
  }

  aboutToDisappear(): void {
    this.request++;
  }

  // An outgoing sheet can finish animating after another one has opened.
  // Invalidate the read on the visibility change, never on animation end.
  private detailsChanged(): void {
    if (!this.details) {
      this.request++;
      this.content = undefined;
    }
  }

  private directoryChanged(): void {
    const moved = this.lastPath !== this.folder.path;
    this.lastPath = this.folder.path;
    if (moved) this.updatePath();
    this.filter(moved);
  }

  private updatePath(): void {
    this.crumbs = pathBar(this.folder.path, this.wide);
    this.pathScroll.scrollEdge(Edge.End);
  }

  private queryChanged(): void {
    this.filter();
  }

  private filter(reset: boolean = true): void {
    const filtered = visibleFiles(this.folder.entries, this.query, this.order);
    this.rows.replace(filtered);
    this.count = filtered.length;
    if (reset) {
      if (this.grid) this.tiles.scrollEdge(Edge.Top);
      else this.list.scrollEdge(Edge.Top);
    }
  }

  private go(path: string): void {
    if (!this.busy) this.browse(path, this.folder.hidden);
  }

  private open(item: FileEntry): void {
    if (this.busy) return;
    if (item.kind === 'folder') {
      this.go(childPath(this.folder.path, item.name));
    } else if (item.kind === 'file') {
      this.inspect(item.name);
    } else {
      this.getUIContext().showAlertDialog({ title: item.name,
        message: entryType(item) + '无法直接预览或导出，可在终端中查看。', confirm: { value: '知道了', action: () => {} } });
    }
  }

  private sortBy(order: string): void {
    this.order = order;
    this.filter();
  }

  private async inspect(name: string): Promise<void> {
    if (this.busy) return;
    const ticket = ++this.request;
    this.selected = name;
    this.pathInput = this.folder.path;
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

  private async copyPath(path: string): Promise<void> {
    try {
      const data = pasteboard.createData(pasteboard.MIMETYPE_TEXT_PLAIN, path);
      const property = data.getProperty();
      property.shareOption = pasteboard.ShareOption.LOCALDEVICE;
      data.setProperty(property);
      await pasteboard.getSystemPasteboard().setData(data);
      this.notify('已复制完整路径');
    } catch (_) {
      this.notify('未能复制路径');
    }
  }

  private tint(item: FileEntry): string {
    if (item.kind !== 'file') return this.p.muted;
    switch (fileType(item.name)) {
      case '代码': return this.p.dark ? '#87DBC5' : '#117562';
      case '图片': case '视频': case '音频': return this.p.dark ? '#C4A4FF' : '#8049BD';
      case '压缩包': return this.p.dark ? '#FFAF82' : '#AB541F';
      default: return this.p.accent;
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
  tool(icon: Resource, label: string, run: () => void, requiresParent: boolean = false) {
    Button({ type: ButtonType.Normal }) {
      SymbolGlyph(icon).fontSize(20).fontColor([this.p.accent])
    }.width(40).height(40).padding(0).borderRadius(10).backgroundColor(Color.Transparent)
      .accessibilityText(label).enabled(!this.busy && (!requiresParent || this.folder.path !== '/')).onClick(run)
  }

  @Builder
  place(item: Place) {
    Button({ type: ButtonType.Normal }) {
      Row({ space: 10 }) {
        SymbolGlyph(item.path === HOME ? $r('sys.symbol.house') :
          (item.path === '/' ? $r('sys.symbol.rectangle_stack') :
          (item.path === WORKSPACE ? $r('sys.symbol.folder_badge_star') : $r('sys.symbol.doc_text'))))
          .fontSize(19).fontColor([this.p.accent])
        Text(item.title).fontSize(15).layoutWeight(1).maxLines(1)
          .fontColor(this.folder.path === item.path ? this.p.accent : this.p.foreground)
        if (this.folder.path === item.path) {
          SymbolGlyph($r('sys.symbol.checkmark')).fontSize(15).fontColor([this.p.accent])
        }
      }.width('100%')
    }.height(46).width('100%').borderRadius(14).padding({ left: 12, right: 12 })
      .accessibilitySelected(this.folder.path === item.path)
      .backgroundColor(this.folder.path === item.path ? this.p.selected : this.p.surface)
      .enabled(!this.busy).onClick(() => {
        this.details = false;
        this.go(item.path);
      })
  }

  @Builder
  fileTools() {
    Row() {
      this.tool($r('sys.symbol.arrow_up'), '上一级目录', () => this.go(parentPath(this.folder.path)), true)
      Scroll(this.pathScroll) {
        Row() {
          ForEach(this.crumbs, (item: Place, index: number) => {
            if (index > 0) {
              SymbolGlyph($r('sys.symbol.chevron_right')).fontSize(20).width(16).height(20)
                .fontColor([this.p.muted]).accessibilityLevel('no')
            }
            Button(item.title, { type: ButtonType.Normal }).fontSize(16).height(44)
              .fontWeight(this.folder.path === item.path ? FontWeight.Bold : FontWeight.Medium)
              .constraintSize({ maxWidth: 200 }).padding({ left: 7, right: 7 })
              .fontColor(this.folder.path === item.path ? this.p.foreground : this.p.accent)
              .backgroundColor(Color.Transparent).accessibilityText(this.folder.path === item.path ?
                '查看完整路径，' + item.path : item.path)
              .onClick(() => {
                if (this.folder.path === item.path) this.inspect('');
                else this.go(item.path);
              })
          }, (item: Place) => item.path)
        }.onSizeChange(() => this.pathScroll.scrollEdge(Edge.End))
      }.scrollable(ScrollDirection.Horizontal).scrollBar(BarState.Off).layoutWeight(1).align(Alignment.Start)
        .fadingEdge(true, { fadingEdgeLength: LengthMetrics.vp(16) })
        .onSizeChange(() => this.pathScroll.scrollEdge(Edge.End))
      Button('前往').height(40).padding({ left: 8, right: 10 }).fontSize(15).fontColor(this.p.accent)
        .backgroundColor(Color.Transparent).accessibilityText('常用位置和路径输入')
        .enabled(!this.busy).onClick(() => this.inspect(''))
      if (this.folder.writable || (!this.count && (this.busy || !!this.hint))) {
        Button('导入').height(34).padding({ left: 13, right: 13 }).fontSize(14)
          .fontColor(this.p.onAccent).backgroundColor(this.p.accent)
          .enabled(!this.busy && this.folder.writable).accessibilityText('从手机导入到当前目录')
          .onClick(() => this.transfer(''))
      } else {
        Row({ space: 4 }) {
          SymbolGlyph($r('sys.symbol.lock')).fontSize(13).fontColor([this.p.muted])
          Text('只读').fontSize(13).fontColor(this.p.muted)
        }.width(54).justifyContent(FlexAlign.Center)
      }
    }.height(46).width('100%')
    Row() {
      Search({ value: this.query, placeholder: '搜索当前目录' }).height(40).borderRadius(20).layoutWeight(1)
        .accessibilityText('搜索当前目录')
        .searchIcon({ color: this.p.muted, size: 18 })
        .fontColor(this.p.foreground).placeholderColor(this.p.muted).backgroundColor(this.p.surface)
        .onChange((value: string) => { this.query = value; })
      if (this.busy) {
        LoadingProgress().width(40).height(40).padding(10).color(this.p.accent).accessibilityText(this.operation)
      } else {
        this.tool($r('sys.symbol.arrow_clockwise'), '刷新目录', () => this.go(this.folder.path))
      }
    }.width('100%').height(46)
    Row({ space: 4 }) {
      Text(fileSummary(this.count, this.folder.entries.length, this.query))
        .fontSize(13).fontColor(this.query.trim() ? this.p.accent : this.p.muted).layoutWeight(1)
        .maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis }).margin({ left: 6 })
      Button({ type: ButtonType.Normal }) {
        Row({ space: 5 }) {
          SymbolGlyph($r('sys.symbol.eye')).fontSize(16).fontColor([this.folder.hidden ? this.p.accent : this.p.secondary])
          Text('隐藏项').fontSize(13).fontColor(this.folder.hidden ? this.p.selectedText : this.p.secondary)
        }.padding({ left: 8, right: 8 }).height(30).borderRadius(15)
          .backgroundColor(this.folder.hidden ? this.p.selected : Color.Transparent)
      }.height(40).padding(0).backgroundColor(Color.Transparent).enabled(!this.busy)
        .accessibilitySelected(this.folder.hidden).accessibilityText(this.folder.hidden ? '隐藏点文件' : '显示隐藏项目')
        .onClick(() => this.browse(this.folder.path, !this.folder.hidden))
      Button({ type: ButtonType.Normal }) {
        Row({ space: 5 }) {
          SymbolGlyph($r('sys.symbol.sort')).fontSize(16).fontColor([this.p.secondary])
          Text(this.order).fontSize(13).fontColor(this.p.secondary)
        }
      }.height(40).padding({ left: 6, right: 6 }).backgroundColor(Color.Transparent).accessibilityText('排序，' + this.order)
        .bindMenu([
          { value: '名称升序', action: () => this.sortBy('名称升序') },
          { value: '名称降序', action: () => this.sortBy('名称降序') },
          { value: '类型', action: () => this.sortBy('类型') }
        ])
      if (this.grid) {
        this.tool($r('sys.symbol.list_bullet'), '切换到列表', () => { this.grid = false; })
      } else {
        this.tool($r('sys.symbol.square_grid_2x2'), '切换到网格', () => { this.grid = true; })
      }
    }.width('100%').height(40).margin({ bottom: 4 })
  }

  @Builder
  glyph(item: FileEntry, size: number) {
    if (item.kind === 'folder') {
      SymbolGlyph($r('sys.symbol.folder_fill')).fontSize(size).fontColor([this.p.dark ? '#FFD277' : '#EAA126'])
    } else {
      SymbolGlyph(item.kind === 'file' ? this.icon(item.name) : (item.kind === 'link' ? $r('sys.symbol.link') : $r('sys.symbol.doc')))
        .fontSize(size - 3).fontColor([this.tint(item)])
    }
  }

  @Builder
  fileRow(item: FileEntry) {
    Row({ space: 4 }) {
      Button({ type: ButtonType.Normal }) {
        Row({ space: 11 }) {
          Stack() { this.glyph(item, 26) }
            .width(38).height(38).backgroundColor(this.p.raised).borderRadius(11)
          Column({ space: 3 }) {
            Text(item.name).fontSize(15).fontWeight(FontWeight.Medium).fontColor(this.p.foreground).width('100%')
              .maxLines(1).ellipsisMode(EllipsisMode.CENTER).textOverflow({ overflow: TextOverflow.Ellipsis })
            if (item.kind !== 'folder') {
              Text(entryType(item)).fontSize(12).fontColor(this.p.muted)
            }
          }.layoutWeight(1).alignItems(HorizontalAlign.Start)
          if (item.kind === 'folder') {
            SymbolGlyph($r('sys.symbol.chevron_right')).fontSize(24).width(24).height(24).fontColor([this.p.muted]).accessibilityLevel('no').margin({ right: 5 })
          }
        }.width('100%').constraintSize({ minHeight: 56 }).padding({ top: 8, bottom: 8, left: 12 })
      }.layoutWeight(1).padding(0).backgroundColor(Color.Transparent)
        .onClick(() => this.open(item)).accessibilityText(entryType(item) + '，' + item.name)
      if (item.kind === 'file') {
        this.tool($r('sys.symbol.arrow_down_to_line'), '导出 ' + item.name, () => this.transfer(item.name))
      }
    }.enabled(!this.busy).width('100%').padding({ right: 8 }).backgroundColor(this.p.surface)
  }

  @Builder
  browser() {
    if (!this.count) {
      Column({ space: 12 }) {
        if (this.busy) {
          Text(this.operation).fontSize(14).fontColor(this.p.muted)
        } else {
          SymbolGlyph(this.query ? $r('sys.symbol.magnifyingglass') : $r('sys.symbol.folder'))
            .fontSize(44).fontColor([this.p.muted])
          Text(this.hint && !this.folder.entries.length ? '无法读取目录' : (this.query ? '没有匹配的项目' : '空文件夹'))
            .fontSize(17).fontColor(this.p.foreground)
          if (this.hint && !this.folder.entries.length) {
            Text(this.hint).fontSize(14).fontColor(this.p.secondary).textAlign(TextAlign.Center).padding({ left: 18, right: 18 })
            Button('重新读取').height(42).fontSize(15).fontColor(this.p.onAccent).backgroundColor(this.p.accent)
              .onClick(() => this.go(this.folder.path))
          } else if (this.query) {
            Button('清除搜索').fontSize(14).backgroundColor(this.p.surface).fontColor(this.p.accent)
              .onClick(() => { this.query = ''; })
          } else if (this.folder.writable) {
            Button('从手机导入文件').fontSize(15).fontColor(this.p.accent).backgroundColor(this.p.selected)
              .onClick(() => this.transfer(''))
          } else {
            Text('此目录只读').fontSize(14).fontColor(this.p.muted)
          }
        }
      }.layoutWeight(1).width('100%').justifyContent(FlexAlign.Center).padding({ bottom: this.inset })
    } else if (this.grid) {
      Grid(this.tiles) {
        LazyForEach(this.rows, (item: FileEntry) => {
          GridItem() {
            Button({ type: ButtonType.Normal }) {
              Column({ space: 4 }) {
                this.glyph(item, 36)
                Text(item.name).fontSize(13).height(36).maxLines(2).width('100%')
                  .wordBreak(WordBreak.BREAK_ALL).textAlign(TextAlign.Center)
                  .fontColor(this.p.foreground).textOverflow({ overflow: TextOverflow.Ellipsis })
              }.width('100%').padding({ left: 6, right: 6 })
            }.width('100%').height(96).padding(0).borderRadius(14).backgroundColor(this.p.surface)
              .enabled(!this.busy).accessibilityText(entryType(item) + '，' + item.name)
              .onClick(() => this.open(item))
          }.height(96)
        }, (item: FileEntry) => item.kind + ':' + item.name)
      }.layoutWeight(1).width('100%').columnsTemplate('1fr '.repeat(this.columns).trim())
        .columnsGap(5).rowsGap(5).contentEndOffset(this.inset)
    } else {
      List({ scroller: this.list }) {
        LazyForEach(this.rows, (item: FileEntry) => {
          ListItem() { this.fileRow(item) }
        }, (item: FileEntry) => item.kind + ':' + item.name)
      }.layoutWeight(1).width('100%').divider({ strokeWidth: 0.5, color: this.p.border, startMargin: 61, endMargin: 12 })
        .contentEndOffset(this.inset).borderRadius(16).clip(true)
    }
  }

  @Builder
  locations() {
    Scroll() {
      Column({ space: 4 }) {
        Row({ space: 8 }) {
          TextInput({ text: this.pathInput, placeholder: '输入 / 或 ~/ 开头的路径' }).layoutWeight(1)
            .fontColor(this.p.foreground).backgroundColor(this.p.dark ? this.p.raised : this.p.background)
            .caretColor(this.p.accent).enterKeyType(EnterKeyType.Go).selectAll(true)
            .cancelButton({ style: CancelButtonStyle.INPUT })
            .onChange((value: string) => { this.pathInput = value; })
            .onSubmit(() => this.jump())
          Button('前往').fontSize(15).fontColor(this.p.onAccent).backgroundColor(this.p.accent)
            .enabled(!this.busy && !!directoryPath(this.pathInput)).onClick(() => this.jump())
        }.width('100%').margin({ bottom: 6 })
        Row() {
          Text('常用位置').fontSize(14).fontWeight(FontWeight.Medium).fontColor(this.p.secondary)
          Blank()
          Button('复制当前路径').fontSize(14).height(40).fontColor(this.p.accent).backgroundColor(Color.Transparent)
            .onClick(() => this.copyPath(this.folder.path))
        }.width('100%').padding({ left: 12 })
        if (this.pathInput && !directoryPath(this.pathInput)) {
          Text('请用 / 或 ~/ 开头，不支持 .. 跳转。').fontSize(13).fontColor(this.p.warning).width('100%')
        }
        ForEach(PLACES, (item: Place) => { this.place(item) }, (item: Place) => item.path)
      }.width('100%').padding({ left: 14, right: 14, top: 16, bottom: 12 })
    }.width('100%').height('100%').align(Alignment.Top)
  }

  @Builder
  inspector() {
    Column({ space: 8 }) {
      Row({ space: 10 }) {
        SymbolGlyph(this.icon(this.selected)).fontSize(21).fontColor([this.p.accent])
        Text(this.selected).fontSize(17).fontWeight(FontWeight.Medium).fontColor(this.p.foreground)
          .maxLines(2).textOverflow({ overflow: TextOverflow.Ellipsis }).layoutWeight(1)
          .copyOption(CopyOptions.LocalDevice)
        this.tool($r('sys.symbol.rectangle_on_rectangle'), '复制文件完整路径',
          () => this.copyPath(childPath(this.folder.path, this.selected)))
        Button('完成').backgroundColor(Color.Transparent).fontColor(this.p.accent).fontSize(14).padding(8)
          .onClick(() => { this.details = false; })
      }.width('100%')
      Scroll() {
        Column({ space: 8 }) {
          Text(childPath(this.folder.path, this.selected)).fontSize(13).fontColor(this.p.muted)
            .width('100%').copyOption(CopyOptions.LocalDevice).wordBreak(WordBreak.BREAK_ALL)
          if (this.error) {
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
      if (!this.error) {
        Button('导出到手机', { type: ButtonType.Normal }).width('100%').height(46).borderRadius(12)
          .fontColor(this.p.onAccent).backgroundColor(this.p.accent).enabled(!this.busy)
          .onClick(() => { this.details = false; this.transfer(this.selected); })
      } else {
        Button('重试预览').width('100%').height(46).enabled(!this.busy)
          .fontColor(this.p.onAccent).backgroundColor(this.p.accent)
          .onClick(() => this.inspect(this.selected))
      }
    }.width('100%').height('100%').padding(18)
  }

  private jump(): void {
    const path = directoryPath(this.pathInput);
    if (!path || this.busy) return;
    this.details = false;
    this.go(path);
  }

  @Builder
  directory() {
    Column() {
      this.fileTools()
      if (this.hint && this.folder.entries.length) {
        Text(this.hint).width('100%').fontSize(13).fontColor(this.p.warning).margin({ bottom: 8 })
      }
      if (this.busy && this.progress >= 0) {
        Row({ space: 8 }) {
          Text(this.operation).layoutWeight(1).fontSize(13).fontColor(this.p.secondary)
            .maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
          Text(this.progress + '%').fontSize(13).fontColor(this.p.accent)
        }.height(26).width('100%')
        Progress({ value: this.progress, total: 100 }).width('100%').color(this.p.accent)
      }
      this.browser()
    }.layoutWeight(1).height('100%').padding({ left: 10, right: 10 })
      .onSizeChange((_old: SizeOptions, next: SizeOptions) => {
        this.columns = gridColumns(Number(next.width));
      })
  }

  @Builder
  sheet() {
    if (this.selected) {
      this.inspector()
    } else {
      this.locations()
    }
  }

  build() {
    Row() {
      if (this.wide) {
        Column({ space: 8 }) {
          ForEach(PLACES, (item: Place) => { this.place(item) }, (item: Place) => item.path)
        }.width(142).height('100%').padding({ left: 6, right: 6, top: 8 }).backgroundColor(this.p.surface)
      }
      this.directory()
    }.width('100%').height('100%')
      .backgroundColor(this.p.background)
      .bindSheet($$this.details, this.sheet(), {
        height: this.selected ? '88%' : 382, preferType: this.wide ? SheetType.SIDE : SheetType.BOTTOM,
        width: this.wide ? 440 : '100%', backgroundColor: this.p.surface, showClose: false, dragBar: !this.wide
      })
  }
}
