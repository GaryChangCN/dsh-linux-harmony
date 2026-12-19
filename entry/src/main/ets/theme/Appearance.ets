// SPDX-License-Identifier: GPL-2.0-only
import { common, ConfigurationConstant } from '@kit.AbilityKit';
import { DARK_CANVAS, LIGHT_CANVAS, frameDark } from './WebTheme';
import { window } from '@kit.ArkUI';
import { preferences } from '@kit.ArkData';

export function initializeAppearance(context: common.UIAbilityContext): void {
  let mode = 'system';
  let accent = 'blue';
  try {
    const saved = preferences.getPreferencesSync(context, { name: 'harmosail-appearance' });
    mode = String(saved.getSync('mode', mode));
    accent = String(saved.getSync('accent', accent));
  } catch (_) {
    // A transient read failure must never replace the preferences on disk.
  }
  AppStorage.setOrCreate<string>('appearanceMode', ['system', 'light', 'dark'].includes(mode) ? mode : 'system');
  AppStorage.setOrCreate<string>('appearanceAccent', ['green', 'blue', 'purple', 'graphite'].includes(accent) ? accent : 'blue');
  refreshAppearance(context, context.config.colorMode === ConfigurationConstant.ColorMode.COLOR_MODE_DARK);
}

export class AppPalette {
  dark: boolean = true;
  background: string = DARK_CANVAS;
  canvas: string = DARK_CANVAS;
  surface: string = '#232324';
  raised: string = '#2C2C2E';
  selected: string = '#172F56';
  foreground: string = '#F2F2F2';
  secondary: string = '#C6C6CB';
  muted: string = '#A5A5AB';
  accent: string = '#82B1FF';
  onAccent: string = '#0A2048';
  selectedText: string = '#C7DEFF';
  border: string = '#39393C';
  warning: string = '#FF9D91';
  overlay: string = '#EB151517';
}

export function makePalette(accent: string, dark: boolean): AppPalette {
  const p = new AppPalette();
  p.dark = dark;
  if (!dark) {
    p.background = LIGHT_CANVAS; p.canvas = LIGHT_CANVAS; p.surface = '#F5F6F7'; p.raised = '#FFFFFF';
    p.foreground = '#191919'; p.secondary = '#45454A'; p.muted = '#65656B'; p.border = '#E5E6E8';
    p.selected = '#DFEBFF'; p.selectedText = '#0649BE'; p.accent = '#0A59F7'; p.onAccent = '#FFFFFF';
    p.warning = '#B72619';
  }
  if (accent === 'green') {
    p.selected = dark ? '#254D38' : '#D4ECDD'; p.accent = dark ? '#97E5BF' : '#17643C';
    p.selectedText = dark ? '#D9F8E6' : '#174A2D';
  } else if (accent === 'purple') {
    p.selected = dark ? '#59416C' : '#E9D9F4'; p.accent = dark ? '#D9B8F5' : '#714493';
    p.selectedText = dark ? '#F1DFFF' : '#512B70';
  } else if (accent === 'graphite') {
    p.selected = dark ? '#4B4E56' : '#DCDEE4'; p.accent = dark ? '#D0D3DA' : '#50545E';
    p.selectedText = dark ? '#F2F3F6' : '#30343D';
  }
  p.overlay = '#EB' + p.background.substring(1);
  return p;
}

export function refreshAppearance(context: common.UIAbilityContext, systemDark: boolean): void {
  const mode = AppStorage.get<string>('appearanceMode') ?? 'system';
  const accent = AppStorage.get<string>('appearanceAccent') ?? 'blue';
  const palette = makePalette(accent, mode === 'dark' || (mode === 'system' && systemDark));
  AppStorage.setOrCreate<AppPalette>('appPalette', palette);
  updateWindow(context, palette);
}

export function updateWindow(context: common.UIAbilityContext, native: AppPalette): void {
  const dark = frameDark(native.dark, true, AppStorage.get<string>('chatFrameMode') ?? 'system');
  const palette = dark === native.dark ? native : makePalette('blue', dark);
  window.getLastWindow(context).then((main: window.Window) => {
    main.setWindowBackgroundColor(palette.background);
    main.setWindowSystemBarProperties({ statusBarColor: '#00000000', statusBarContentColor: palette.foreground,
      navigationBarColor: '#00000000', navigationBarContentColor: palette.foreground }).catch(() => {});
  }).catch(() => {});
}

// Loading a page or following the system never writes preferences. Persist
// only the control the user touched, before changing its selected state.
export function saveAppearance(context: common.UIAbilityContext, key: string, value: string): boolean {
  try {
    const saved = preferences.getPreferencesSync(context, { name: 'harmosail-appearance' });
    const previous = saved.getSync(key, '');
    saved.putSync(key, value);
    try {
      saved.flushSync();
    } catch (_) {
      // A later save of the other control must not flush a failed selection.
      if (previous === '') saved.deleteSync(key);
      else saved.putSync(key, previous);
      return false;
    }
  } catch (_) {
    return false;
  }
  AppStorage.setOrCreate<string>(key === 'mode' ? 'appearanceMode' : 'appearanceAccent', value);
  applyAppearance(context);
  return true;
}

export function applyAppearance(context: common.UIAbilityContext): void {
  const mode = AppStorage.get<string>('appearanceMode') ?? 'system';
  context.getApplicationContext().setColorMode(mode === 'dark' ? ConfigurationConstant.ColorMode.COLOR_MODE_DARK :
    (mode === 'light' ? ConfigurationConstant.ColorMode.COLOR_MODE_LIGHT : ConfigurationConstant.ColorMode.COLOR_MODE_NOT_SET));
  refreshAppearance(context, context.config.colorMode === ConfigurationConstant.ColorMode.COLOR_MODE_DARK);
}
