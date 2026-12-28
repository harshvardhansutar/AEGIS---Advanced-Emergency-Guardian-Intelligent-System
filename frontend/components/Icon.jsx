export default function Icon({ name, className = "" }) {
  return (
    <svg className={`icon ${className}`}>
      <use href={`/icons.svg#ico-${name}`} />
    </svg>
  );
}
