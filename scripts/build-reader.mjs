import {build} from 'esbuild';
import {readFileSync,writeFileSync,readdirSync,existsSync} from 'node:fs';
import path from 'node:path';
await build({entryPoints:['scripts/vendor/reader-entry.js'],outfile:'static/vendor/reader/reader.js',bundle:true,format:'esm',minify:true,legalComments:'linked'});
// Keep upstream CSS scoped: the package also includes global body/selection rules.
let css=readFileSync('node_modules/@recogito/text-annotator/dist/text-annotator.css','utf8');
css=css.replace(/html,body\{[^}]*\}/g,'').replace(/\.hovered \*/g,'#reader-markdown .hovered *').replace(/\*::selection,::selection/g,'#reader-markdown ::selection').replace(/::-moz-selection/g,'#reader-markdown ::-moz-selection');
writeFileSync('static/vendor/reader/reader.css',css);
const licenses=[];
for(const entry of readdirSync('node_modules')){
 const dirs=entry.startsWith('@')?readdirSync(path.join('node_modules',entry)).map(n=>entry+'/'+n):[entry];
 for(const name of dirs){const folder=path.join('node_modules',name);if(!existsSync(path.join(folder,'package.json')))continue;
 const pkg=JSON.parse(readFileSync(path.join(folder,'package.json'),'utf8'));
 if(pkg.name.startsWith('@esbuild/')||['esbuild','playwright','playwright-core'].includes(pkg.name))continue;
 for(const file of readdirSync(folder).filter(n=>/^licen[sc]e/i.test(n)))licenses.push(`${pkg.name} ${pkg.version}\n${readFileSync(path.join(folder,file),'utf8')}`);
 }
}
writeFileSync('static/vendor/reader/THIRD-PARTY-NOTICES.txt',licenses.join('\n\n-------------------\n\n'));
