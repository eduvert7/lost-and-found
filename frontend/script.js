/* --------------------------------
   REPORT MODAL
-------------------------------- */

const modal = document.getElementById("modal");

let reportType = "lost";


function openModal(type = "lost") {

    modal.classList.add("show");

    setReportType(type);
}


function closeModal() {

    modal.classList.remove("show");
}


function setReportType(type) {

    reportType = type;

    const lostButton = document.getElementById("lostType");
    const foundButton = document.getElementById("foundType");

    lostButton.classList.remove("active");
    foundButton.classList.remove("active");

    if (type === "lost") {
        lostButton.classList.add("active");
    } else {
        foundButton.classList.add("active");
    }
}


/* Close modal when clicking outside */

modal.addEventListener("click", function(event) {

    if (event.target === modal) {
        closeModal();
    }

});


/* --------------------------------
   SUBMIT REPORT
-------------------------------- */

function submitReport(event) {

    event.preventDefault();

    const name =
        document.getElementById("itemName").value;

    const location =
        document.getElementById("itemLocation").value;

    const description =
        document.getElementById("itemDescription").value;


    console.log({
        type: reportType,
        name: name,
        location: location,
        description: description
    });


    alert(
        `Your ${reportType} item has been reported!`
    );


    document.querySelector("form").reset();

    closeModal();
}


/* --------------------------------
   FILTER ITEMS
-------------------------------- */

function filterItems(type, button) {

    const cards =
        document.querySelectorAll(".item-card");

    const buttons =
        document.querySelectorAll(".filter");


    buttons.forEach(function(btn) {
        btn.classList.remove("active");
    });

    button.classList.add("active");


    cards.forEach(function(card) {

        if (type === "all") {
            card.style.display = "block";
        }

        else if (card.dataset.type === type) {
            card.style.display = "block";
        }

        else {
            card.style.display = "none";
        }

    });

}


/* --------------------------------
   SEARCH
-------------------------------- */

function searchItems() {

    const query =
        document
        .getElementById("searchInput")
        .value
        .toLowerCase();


    const cards =
        document.querySelectorAll(".item-card");


    cards.forEach(function(card) {

        const name =
            card.dataset.name.toLowerCase();


        if (name.includes(query)) {
            card.style.display = "block";
        }

        else {
            card.style.display = "none";
        }

    });

}


/* --------------------------------
   MATCHING DEMO
-------------------------------- */

function runMatch() {

    const scoreElement =
        document.getElementById("matchScore");


    let score = 0;

    scoreElement.innerText = "—";


    const interval =
        setInterval(function() {

            score += 5;

            scoreElement.innerText =
                score + "%";


            if (score >= 90) {

                clearInterval(interval);

                scoreElement.innerText = "91%";

            }

        }, 50);

}