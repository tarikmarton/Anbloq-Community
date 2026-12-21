const mainForum = document.querySelector("#id_category");
const subcategory = document.querySelector("#id_subcategory");

if (mainForum && subcategory) {
  const options = Array.from(subcategory.options, (option) => option.cloneNode(true));

  const updateSubcategories = ({ preserveSelection = false } = {}) => {
    const mainForumId = mainForum.value;
    const previousValue = preserveSelection ? subcategory.value : "";
    const matchingOptions = options.filter(
      (option) => !option.value || option.dataset.parentId === mainForumId,
    );

    subcategory.replaceChildren(
      ...matchingOptions.map((option) => option.cloneNode(true)),
    );
    subcategory.disabled = !mainForumId;

    if (
      previousValue &&
      matchingOptions.some((option) => option.value === previousValue)
    ) {
      subcategory.value = previousValue;
    } else {
      subcategory.value = "";
    }
  };

  mainForum.addEventListener("change", () => updateSubcategories());
  updateSubcategories({ preserveSelection: true });
}
