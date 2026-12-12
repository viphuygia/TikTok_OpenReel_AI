import React from 'react';

type Animal = 'cat' | 'shiba' | 'capybara' | 'duck';

export const VlogReactionSticker: React.FC<{kind: Animal; size: number}> = ({kind, size}) => {
  const ink = '#322438';
  const coat = {cat: '#c1a5f9', shiba: '#ed9c48', capybara: '#b9845e', duck: '#ffe57b'}[kind];
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" aria-hidden="true" style={{overflow: 'visible'}}>
      <g stroke={ink} strokeWidth="4" strokeLinejoin="round">
        {(kind === 'cat' || kind === 'shiba') && (
          <path d="M18 53 17 17 38 31Q50 25 62 31L83 17 82 53Z" fill={coat}/>
        )}
        {kind === 'capybara' && <path d="M21 43Q13 17 31 23L43 37M65 35Q82 9 84 39" fill={coat}/>}
        <path d={kind === 'capybara'
          ? 'M16 63Q14 36 42 32Q60 26 76 36Q89 44 88 68Q85 87 54 87Q20 87 16 63Z'
          : 'M15 58Q15 30 49 29Q85 29 85 58Q85 86 50 87Q17 87 15 58Z'} fill={coat}/>
        {kind === 'duck' ? (
          <path d="M40 62Q51 50 68 53Q85 58 72 66Q57 74 40 62Z" fill="#ff9b4c"/>
        ) : (
          <path d="M31 71Q32 54 50 57Q67 54 72 70Q65 82 51 80Q36 81 31 71Z" fill="#fff1d5" stroke="none"/>
        )}
        {kind === 'capybara' ? (
          <path d="M27 46H45V60H29L25 53ZM54 46H74L72 58H56ZM45 50H54" fill={ink}/>
        ) : (
          <path d={kind === 'shiba' ? 'M31 53l9-3m20-1 9-3' : 'M35 50v4m24-4v4'} strokeLinecap="round"/>
        )}
        {kind !== 'duck' && <path d="M47 63h8m-4 1q0 9-8 7m8-7q1 9 8 5" fill="none" strokeLinecap="round"/>}
        {kind === 'cat' && <path d="M17 63l10 2m-12 4 12 2m47-6 10-3m-10 9 11-2" strokeWidth="2.5" strokeLinecap="round"/>}
      </g>
    </svg>
  );
};
