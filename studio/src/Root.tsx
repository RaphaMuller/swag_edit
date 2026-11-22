import { MyComposition } from "./Composition";
import { SwagShortComposition } from "./SwagShort";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <SwagShortComposition />
      <MyComposition />
    </>
  );
};
