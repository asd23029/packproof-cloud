// Builds dist/ for a static host: the same files as the Docker image, with the settings and security policy written in.
import { execFileSync } from 'node:child_process';
import { cpSync, readFileSync, rmSync, writeFileSync } from 'node:fs';

const url = process.env.SUPABASE_URL ?? '', key = process.env.SUPABASE_ANON_KEY ?? '';
if (url && !/^https:\/\/[a-z0-9.-]+$/.test(url)) throw new Error('SUPABASE_URL must look like https://project.supabase.co');
if (key.startsWith('sb_secret_') || (key.split('.')[1] && Buffer.from(key.split('.')[1], 'base64url').includes('service_role'))) throw new Error('SUPABASE_ANON_KEY is a secret key. Use the publishable key.');

execFileSync('deploy/build.sh', ['web'], { stdio: 'inherit' });
rmSync('dist', { recursive: true, force: true });
cpSync('web', 'dist', { recursive: true });
writeFileSync('dist/config.json', JSON.stringify({ url, key }));

const policy = `default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ${url}; object-src 'none'; base-uri 'none'; form-action 'self'`;
const page = readFileSync('dist/index.html', 'utf8'), at = '<meta charset="utf-8">';
if (!page.includes(at)) throw new Error('index.html: charset tag not found');
writeFileSync('dist/index.html', page.replace(at, `${at}\n<meta http-equiv="Content-Security-Policy" content="${policy}">\n<meta name="referrer" content="strict-origin-when-cross-origin">`));
console.log(`dist ready, company accounts ${url && key ? 'on' : 'off'}`);
