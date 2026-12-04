/** Maps a module's free-form icon name onto the small set of lucide icons the slots use. */
import { Cpu, Database, Layers, Plug, Puzzle, Sliders, Sparkles } from 'lucide-react';
import type { CSSProperties } from 'react';

export function PluginIcon({ name, className, style }: { name?: string; className?: string; style?: CSSProperties }) {
  const key = (typeof name === 'string' ? name : 'plug').toLowerCase();
  if (key === 'database' || key === 'storage' || key === 'folder') return <Database className={className} style={style} />;
  if (key === 'cpu' || key === 'chip' || key === 'brain' || key === 'gpu') return <Cpu className={className} style={style} />;
  if (key === 'sparkles' || key === 'ai') return <Sparkles className={className} style={style} />;
  if (key === 'sliders' || key === 'settings') return <Sliders className={className} style={style} />;
  if (key === 'layers') return <Layers className={className} style={style} />;
  if (key === 'puzzle') return <Puzzle className={className} style={style} />;
  return <Plug className={className} style={style} />;
}
