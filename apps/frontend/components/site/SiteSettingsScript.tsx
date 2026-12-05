import { THEME_KEY } from './siteSettingsKeys';

/**
 * Runs while the HTML is parsed, before the first paint: applies stored settings to the parent
 * `.aj-root` so visitors never see defaults first. Keys match `usePersistentState` in SiteRootClient
 * and PublicSite.
 */
const SETTINGS_SCRIPT = `(function(){try{
var r=document.currentScript.parentElement;
var g=function(k){var v=localStorage.getItem(k);return v===null?null:JSON.parse(v)};
var t=g('${THEME_KEY}');
if(t!=='light'&&t!=='dark')t=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
r.setAttribute('data-theme',t);
if(g('aidjobs.contrast')===true)r.setAttribute('data-contrast','high');
if(g('aidjobs.motion')===true)r.setAttribute('data-motion','reduce');
var s=g('aidjobs.textSize');if(s==='l'||s==='xl')r.setAttribute('data-text',s);
if(g('aidjobs.menuCollapsed')===true)r.setAttribute('data-menu','collapsed');
var p=g('aidjobs.split');if(typeof p==='number'&&p>=42&&p<=68)r.style.setProperty('--split',p+'%');
}catch(e){}})();`;

/** Inline script must be a direct child of `.aj-root` (uses `document.currentScript.parentElement`). */
export default function SiteSettingsScript() {
  return <script dangerouslySetInnerHTML={{ __html: SETTINGS_SCRIPT }} />;
}