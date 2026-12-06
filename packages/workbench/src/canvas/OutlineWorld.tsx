/** 大纲与世界资料画布：层级大纲与人物卡，只读展示。 */
import React from 'react';
import type { OutlineWorldResourceDTO } from '../types';

export function OutlineWorldCanvas({ resource }: { resource: OutlineWorldResourceDTO }): React.ReactElement {
  return (
    <div className="wb-outline">
      <section aria-label="大纲">
        <h3>{resource.title} · 大纲</h3>
        <ol className="wb-outline-tree">
          {resource.outline.map((node) => (
            <li key={node.nodeId} data-depth={node.depth} style={{ paddingLeft: `${(node.depth - 1) * 16}px` }}>
              <span className="wb-outline-title">{node.title}</span>
              <span className="wb-muted wb-small">{node.summary}</span>
            </li>
          ))}
        </ol>
      </section>
      <section aria-label="人物">
        <h3>人物</h3>
        <ul className="wb-characters">
          {resource.characters.map((character) => (
            <li key={character.characterId} className="wb-character">
              <span className="wb-character-name">{character.name}</span>
              <span className="wb-pill">{character.role}</span>
              <p className="wb-muted wb-small">{character.note}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
