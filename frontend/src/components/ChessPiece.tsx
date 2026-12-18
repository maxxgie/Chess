const WHITE_FILL = "#f7f2e7";
const WHITE_SHADE = "#cfc6b0";
const BLACK_FILL = "#242830";
const BLACK_SHADE = "#0d0f13";

interface ChessPieceProps {
  symbol: string;
  className?: string;
  style?: React.CSSProperties;
  alt?: string;
}

export function ChessPiece({ symbol, className, style, alt }: ChessPieceProps) {
  const kind = symbol.toUpperCase();
  const isWhite = symbol === symbol.toUpperCase();
  const fill = isWhite ? WHITE_FILL : BLACK_FILL;
  const shade = isWhite ? WHITE_SHADE : BLACK_SHADE;
  const stroke = isWhite ? "#16181d" : "#c9d1d9";

  return (
    <svg
      className={className}
      style={style}
      viewBox="0 0 100 100"
      role="img"
      aria-label={alt ?? symbol}
      xmlns="http://www.w3.org/2000/svg"
    >
      {kind === "P" && (
        <>
          <circle cx="50" cy="31" r="13" fill={fill} stroke={stroke} strokeWidth="3.2" />
          <path d="M35 78 C36 60 42 52 50 48 C58 52 64 60 65 78 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M28 78 H72 V86 H28 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M36 70 C41 64 45 60 50 57" fill="none" stroke={shade} strokeWidth="2.4" strokeLinecap="round" />
        </>
      )}
      {kind === "R" && (
        <>
          <path d="M26 22 H38 V32 H44 V22 H56 V32 H62 V22 H74 V38 L67 46 V66 L74 78 H26 L33 66 V46 L26 38 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M31 78 H69 V87 H31 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M36 48 V64 M64 48 V64" stroke={shade} strokeWidth="2.6" strokeLinecap="round" />
          <path d="M40 26 V35 M60 26 V35" stroke={shade} strokeWidth="2.2" />
        </>
      )}
      {kind === "N" && (
        <>
          <path d="M34 80 C33 66 36 56 43 50 C37 48 32 43 33 35 C34 28 41 23 48 22 C53 15 61 15 68 19 C78 24 82 37 80 50 C78 63 72 70 70 80 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M62 25 C66 27 68 30 69 33" fill="none" stroke={shade} strokeWidth="2.4" strokeLinecap="round" />
          <circle cx="52" cy="38" r="3.2" fill={stroke} />
          <path d="M66 38 C62 40 58 42 55 46" fill="none" stroke={stroke} strokeWidth="2.6" strokeLinecap="round" />
          <path d="M28 80 H74 V88 H28 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M44 55 C47 59 47 64 45 69" fill="none" stroke={shade} strokeWidth="2.4" strokeLinecap="round" />
        </>
      )}
      {kind === "B" && (
        <>
          <circle cx="50" cy="19" r="5.5" fill={fill} stroke={stroke} strokeWidth="3" />
          <path d="M50 25 C62 30 70 43 68 56 C66 66 58 72 50 73 C42 72 34 66 32 56 C30 43 38 30 50 25 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M50 33 V64" stroke={shade} strokeWidth="2.6" strokeLinecap="round" />
          <path d="M42 46 H58" stroke={shade} strokeWidth="2.6" strokeLinecap="round" />
          <path d="M32 73 H68 V79 H32 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M28 79 H72 V88 H28 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
        </>
      )}
      {kind === "Q" && (
        <>
          <circle cx="20" cy="30" r="5" fill={fill} stroke={stroke} strokeWidth="2.6" />
          <circle cx="36" cy="22" r="5" fill={fill} stroke={stroke} strokeWidth="2.6" />
          <circle cx="50" cy="16" r="5.5" fill={fill} stroke={stroke} strokeWidth="2.6" />
          <circle cx="64" cy="22" r="5" fill={fill} stroke={stroke} strokeWidth="2.6" />
          <circle cx="80" cy="30" r="5" fill={fill} stroke={stroke} strokeWidth="2.6" />
          <path d="M22 34 L32 62 L50 42 L68 62 L78 34 L84 68 H16 Z" fill={fill} stroke={stroke} strokeWidth="3" strokeLinejoin="round" />
          <path d="M31 62 H69 L74 76 H26 Z" fill={fill} stroke={stroke} strokeWidth="3" strokeLinejoin="round" />
          <path d="M22 76 H78 V88 H22 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M36 52 L42 68 M64 52 L58 68" stroke={shade} strokeWidth="2.2" strokeLinecap="round" />
        </>
      )}
      {kind === "K" && (
        <>
          <path d="M50 10 V28 M42 17 H58" stroke={stroke} strokeWidth="4" strokeLinecap="round" />
          <path d="M50 30 C62 30 70 40 68 52 C77 58 83 68 82 80 H18 C17 68 23 58 32 52 C30 40 38 30 50 30 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M42 66 C46 60 54 60 58 66" fill="none" stroke={shade} strokeWidth="2.6" strokeLinecap="round" />
          <path d="M24 80 H76 V89 H24 Z" fill={fill} stroke={stroke} strokeWidth="3.2" strokeLinejoin="round" />
          <path d="M31 54 C36 61 40 64 44 66" fill="none" stroke={shade} strokeWidth="2.4" strokeLinecap="round" />
          <path d="M69 54 C64 61 60 64 56 66" fill="none" stroke={shade} strokeWidth="2.4" strokeLinecap="round" />
        </>
      )}
    </svg>
  );
}
