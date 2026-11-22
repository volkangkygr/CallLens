export default function Skeleton({ lines = 4 }) {
  return (
    <div className="mt-6 space-y-3">
      <p className="sr-only">Yükleniyor</p>
      <div aria-hidden="true" className="space-y-3">
        {Array.from({ length: lines }, (_, index) => (
          <div key={index} className="skeleton h-10 rounded-xl" />
        ))}
      </div>
    </div>
  );
}
