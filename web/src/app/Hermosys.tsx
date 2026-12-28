export function Brand() {
  return <div className="brand">
    <svg width="31" height="31" viewBox="0 0 32 32" aria-hidden="true">
      <path fill="#21916f" d="M1 19A17 17 0 0 1 18 2 17 17 0 0 1 1 19Z"/>
      <path fill="#075541" d="M9 23A22 22 0 0 1 31 1 22 22 0 0 1 9 23Z"/>
      <path fill="#4bab77" d="M4 25h25a17 17 0 0 1-25 0Z"/>
    </svg>
    Hermosys
  </div>
}

export function Landscape() {
  return <svg className="landscape" viewBox="0 0 250 166" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="land" x1="0" y1="0" x2="0" y2="1">
        <stop stopColor="#c2dbca"/><stop offset="1" stopColor="#edf3ee"/>
      </linearGradient>
      <path id="pine" d="M0 0 -3 10 -1.5 9 -5 17 -3 16 -7 25 -1 24 -1 30 1 30 1 24 7 25 3 16 5 17 1.5 9 3 10Z"/>
    </defs>
    <circle cx="167" cy="53" r="25" fill="#edd7a1"/>
    <path stroke="#87a89b" strokeWidth="1.4" strokeLinecap="round" d="M84 35q5-1 8 3q2-4 7-5m-39 16q4-1 6 2q2-3 5-3m35-26q4 0 6 3q1-3 5-4"/>
    <path fill="#e0ece3" d="M0 84 40 68 53 70 101 46 135 70 163 58 219 80 250 60V166H0Z"/>
    <path fill="url(#land)" d="M0 52Q44 67 62 80T133 89Q169 80 204 67T250 60V166H0Z"/>
    <path fill="#accdbd" d="M0 77Q46 78 91 107T182 111L250 80V166H0Z"/>
    {Array.from({length: 42}, (_, i) => <use key={i} href="#pine" fill="#98bfad"
      transform={`translate(${i*6} ${107+16*Math.sin(i/9)-(i*17)%19}) scale(${.4+(i%5)/10})`}/>)}
    <path fill="#98bfad" d="M0 115Q52 131 110 128T250 91V166H0Z"/>
    <path fill="#7eaa96" d="M0 97Q60 105 101 132T250 146V166H0Z"/>
    <g fill="#558b78">
      {[[0,49,2.4],[18,57,2.6],[39,86,1.7],[55,107,1.1],[69,100,1.6],[193,105,1.2],[207,86,1.7],[230,63,2.3],[244,80,2]].map(([x,y,k]) =>
        <use key={x} href="#pine" transform={`translate(${x} ${y}) scale(${k})`}/>)}
      <path d="M0 110Q50 118 83 143T180 137Q223 116 250 105V166H0Z"/>
    </g>
    <path fill="#397863" d="M0 113Q63 131 136 159Q203 149 250 126V166H0Z"/>
  </svg>
}
