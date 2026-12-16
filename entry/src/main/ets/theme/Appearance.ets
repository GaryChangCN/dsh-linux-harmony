// SPDX-License-Identifier: GPL-2.0-only
import { common, ConfigurationConstant } from '@kit.AbilityKit';
import { window } from '@kit.ArkUI';
import { preferences } from '@kit.ArkData';

export function initializeAppearance(context: common.UIAbilityContext): void {
  const saved = preferences.getPreferencesSync(context, { name: 'harmosail-appearance' });
  const mode = String(saved.getSync('mode', 'system'));
  const accent = String(saved.getSync('accent', 'blue'));
  AppStorage.setOrCreate<string>('appearanceMode', ['system', 'light', 'dark'].includes(mode) ? mode : 'system');
  AppStorage.setOrCreate<string>('appearanceAccent', ['green', 'blue', 'purple', 'graphite'].includes(accent) ? accent : 'blue');
  refreshAppearance(context, context.config.colorMode === ConfigurationConstant.ColorMode.COLOR_MODE_DARK);
}

export class AppPalette {
  dark: boolean = true;
  background: string = '#151E1C';
  canvas: string = '#101815';
  surface: string = '#1C2823';
  raised: string = '#26352E';
  selected: string = '#345644';
  foreground: string = '#EDF7F1';
  secondary: string = '#B8C9BF';
  muted: string = '#A6B8AE';
  accent: string = '#97E5BF';
  onAccent: string = '#12271D';
  selectedText: string = '#D9F8E6';
  border: string = '#35443E';
  warning: string = '#E0C494';
  overlay: string = '#EB151E1C';
}

export function makePalette(accent: string, dark: boolean): AppPalette {
  const p = new AppPalette();
  p.dark = dark;
  p.background = dark ? '#151517' : '#FFFFFF';
  p.canvas = p.background;
  p.surface = dark ? '#202022' : '#F7F7F8';
  p.raised = dark ? '#303034' : '#EFEFF1';
  p.foreground = dark ? '#FAFAFA' : '#1C1C20';
  p.secondary = dark ? '#C5C5CA' : '#52525B';
  p.muted = dark ? '#A1A1AA' : '#71717A';
  p.accent = dark ? '#8BAAFF' : '#3964FE';
  p.onAccent = dark ? '#142343' : '#FFFFFF';
  p.selected = dark ? '#26304A' : '#EDF2FF';
  p.selectedText = p.accent;
  p.border = dark ? '#343438' : '#E7E7EB';
  p.warning = dark ? '#FFC080' : '#A44515';
  p.overlay = '#EB' + p.background.substring(1);
  return p;
}

export function refreshAppearance(context: common.UIAbilityContext, systemDark: boolean): void {
  const mode = AppStorage.get<string>('appearanceMode') ?? 'system';
  const accent = AppStorage.get<string>('appearanceAccent') ?? 'blue';
  const palette = makePalette(accent, mode === 'dark' || (mode === 'system' && systemDark));
  AppStorage.setOrCreate<AppPalette>('appPalette', palette);
  window.getLastWindow(context).then((main: window.Window) => {
    main.setWindowBackgroundColor(palette.background);
    main.setWindowSystemBarProperties({ statusBarColor: '#00000000', statusBarContentColor: palette.foreground,
      navigationBarColor: '#00000000', navigationBarContentColor: palette.foreground }).catch(() => {});
  }).catch(() => {});
}

export function applyAppearance(context: common.UIAbilityContext): void {
  const mode = AppStorage.get<string>('appearanceMode') ?? 'system';
  const saved = preferences.getPreferencesSync(context, { name: 'harmosail-appearance' });
  saved.putSync('mode', mode);
  saved.putSync('accent', AppStorage.get<string>('appearanceAccent') ?? 'blue');
  saved.flushSync();
  context.getApplicationContext().setColorMode(mode === 'dark' ? ConfigurationConstant.ColorMode.COLOR_MODE_DARK :
    (mode === 'light' ? ConfigurationConstant.ColorMode.COLOR_MODE_LIGHT : ConfigurationConstant.ColorMode.COLOR_MODE_NOT_SET));
  refreshAppearance(context, context.config.colorMode === ConfigurationConstant.ColorMode.COLOR_MODE_DARK);
}
