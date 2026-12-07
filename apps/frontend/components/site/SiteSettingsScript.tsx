import {
  CONTRAST_KEY,
  MENU_COLLAPSED_KEY,
  MOTION_KEY,
  SPLIT_KEY,
  SPLIT_DEFAULT,
  SPLIT_MIN,
  SPLIT_MAX,
  TEXT_SIZE_KEY,
  BOOT_PREFS_GLOBAL,
} from '@/lib/site/siteBootPrefs';
import { THEME_KEY } from './siteSettingsKeys';

/**
 * Runs while the HTML is parsed, before the first paint: applies stored settings to `#aj-root`
 * so visitors never see defaults first. Keys match `usePersistentState` in SiteRootClient
 * and PublicSite.
 *
 * Placed in the root layout `<head>` (not inside a client React tree) so React 19 / Next 16
 * do not flag an inline `<script>` in a component. Targets `#aj-root` once the body parses.
 */
export function buildSiteSettingsBootScript(): string {
  return `(function(){try{
var apply=function(){
var r=document.getElementById('aj-root');
if(!r)return;
r.setAttribute('data-boot','pending');
var g=function(k){var v=localStorage.getItem(k);return v===null?null:JSON.parse(v)};
var t=g('${THEME_KEY}');
if(t!=='light'&&t!=='dark')t=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
r.setAttribute('data-theme',t);
var hc=g('${CONTRAST_KEY}')===true;
if(hc)r.setAttribute('data-contrast','high');else r.setAttribute('data-contrast','normal');
var rm=g('${MOTION_KEY}')===true;
if(rm)r.setAttribute('data-motion','reduce');else r.setAttribute('data-motion','full');
var s=g('${TEXT_SIZE_KEY}');var ts=s==='l'||s==='xl'?s:'m';
if(ts!=='m')r.setAttribute('data-text',ts);else r.removeAttribute('data-text');
var mc=g('${MENU_COLLAPSED_KEY}')===true;
if(mc)r.setAttribute('data-menu','collapsed');else r.removeAttribute('data-menu');
var p=g('${SPLIT_KEY}');var split=typeof p==='number'&&p>=${SPLIT_MIN}&&p<=${SPLIT_MAX}?p:${SPLIT_DEFAULT};
r.style.setProperty('--split',split+'%');
window.${BOOT_PREFS_GLOBAL}={theme:t,textSize:ts,highContrast:hc,reduceMotion:rm,menuCollapsed:mc,split:split};
};
if(document.getElementById('aj-root'))apply();
else document.addEventListener('DOMContentLoaded',apply);
}catch(e){}})();`;
}
