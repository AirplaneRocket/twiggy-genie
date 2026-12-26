// Starter prompts on the empty chat, chosen for the user's diet so we never suggest food they can't eat.
// Dependency-free so `node --test` can load it directly.

const HINGLISH_SWEET = "Mujhe kuch meetha chahiye, 200 ke andar";

export function examplesFor(diet: string, city: string): string[] {
  switch (diet) {
    case "nonveg":
      return ["Something spicy under ₹300, in 30 minutes", `Biryani for two from a well-rated place in ${city}`, HINGLISH_SWEET];
    case "eggetarian":
      return ["Something spicy and veg under ₹300, in 30 minutes", `Egg fried rice from a well-rated place in ${city}`, HINGLISH_SWEET];
    case "veg":
      return ["Something spicy and veg under ₹300, in 30 minutes", `Paneer for two from a well-rated place in ${city}`, HINGLISH_SWEET];
    default: // jain, or anything unexpected: the strictest set is safe for everyone
      return ["A light Jain lunch under ₹300", `A Jain dinner for two from a well-rated place in ${city}`, HINGLISH_SWEET];
  }
}
