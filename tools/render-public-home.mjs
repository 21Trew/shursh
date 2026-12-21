/** Generate the anonymous landing HTML from the existing client renderer. */
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
const root = new URL('../', import.meta.url);
const js=fs.readFileSync(new URL('public/app.js', root),'utf8');
function pick(start,end) {
  const a=js.indexOf(start), b=js.indexOf(end,a+start.length);
  if(a<0||b<0) throw new Error('Public landing renderer changed: '+start);
  return js.slice(a,b);
}
const html=new Function([
  "const landingArtPrefix='/art/crayon/'; const isDemo=false, isPreview=false, currentUser=null, guestDark=false, supportConfig=null, supportManaged=false;",
  'function currentPath(){return "/";}',
  pick('const ico = ','\nfunction esc('),
  pick('const landingArtSizes','\n// Stable default art'),
  pick('function heroArt()','\nfunction navigationSection'),
  pick('function guestThemeToggle()','\nlet themeChoicePending'),
  pick('function header()','\nfunction footer()'),
  pick('function footer()','\n'),
  pick('function home()','\nconst loadingHelpMarkup'),
  'let out; function shell(body){out=body;} home(); return header()+out+footer();'
].join('\n'))()+'\n';
const output=fileURLToPath(new URL('templates/public-home.html',root));
if(process.argv.includes('--check')){
  if(fs.readFileSync(output,'utf8')!==html) throw new Error('Public landing HTML is stale: run node tools/render-public-home.mjs');
}else fs.writeFileSync(output,html);
