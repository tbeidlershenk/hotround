from datetime import datetime
from itertools import product

from bs4 import BeautifulSoup
from logger import logger
from lxml import html
from lxml.html import HtmlElement

from models.course import Course
from models.event import Event
from models.layout import Layout
from models.round import Round
from models.score import Score
from util.consts import Consts
from util.requests import get_request_avoid_rate_limit


class Scraper:
    pdgalive_api_url = "https://www.pdga.com/apps/tournament/live-api/live_results_fetch"

    def get_locations_dgscene(self) -> list[str]:
        response = get_request_avoid_rate_limit(Consts.dgscene_courses_url, sleep_time=5)
        soup = BeautifulSoup(response.content, "html.parser")
        tree: HtmlElement = html.fromstring(str(soup))
        state_elements: list[HtmlElement] = tree.xpath('//div[contains(@class, "list-record")]//a[contains(@href, "/courses/")]')
        locations = [x.get("href").replace("/courses/", "") for x in state_elements]
        return locations

    def get_courses_dgscene(self, location: str) -> list[Course]:
        location_courses = []
        response = get_request_avoid_rate_limit(f"https://www.discgolfscene.com/courses/{location}", sleep_time=5)
        soup = BeautifulSoup(response.content, "html.parser")
        tree: HtmlElement = html.fromstring(str(soup))
        course_link_elements: list[HtmlElement] = tree.xpath('//a[contains(@href, "discgolfscene.com/course")]')
        for course_element in course_link_elements:
            try:
                course_href = course_element.get("href")
                course = Course()
                course.course_id = course_href.split("course/")[1].split("/")[0]
                course.course_name = course_href.split("/")[-1]
                course.course_text = course_element.text_content()
                #course.course_text = course.course_text.replace("\n", "")
                course.course_text = course.course_text.replace("\t", "")
                course.course_text = course.course_text.strip()
                location_courses.append(course)
            except Exception as e:
                logger.info(f"Error scraping location {location}: {str(e).splitlines()[0]}")

        return location_courses

    def get_events_dgscene(self, course_id: int, year: int = datetime.now().year) -> list[Event]:

        # define xpaths and urls
        dgscene_course_tournament_link_xpath = '//a[contains(@href, "/tournaments") and contains(@href, "/course")]'
        dgscene_sanctioned_event_xpath = '//div[contains(@class, "tournament-list list-record")]//a[contains(string(), "{year}")]'
        dgscene_pdga_event_page_xpath = "//div[contains(@class, 'pdga-results-link')]//a"
        pdga_event_page_date_xpath = '//li[contains(@class, "tournament-date")]'
        pdga_event_page_base_url = "https://www.pdga.com/tour/event/"
        dgscene_course_events_url = "https://www.discgolfscene.com/course/{course_id}"

        try:
            url = dgscene_course_events_url.format(course_id=course_id)
            response = get_request_avoid_rate_limit(url)
            soup = BeautifulSoup(response.content, "html.parser")
            tree: HtmlElement = html.fromstring(str(soup))
            course_tournaments_url = tree.xpath(dgscene_course_tournament_link_xpath)[0].get("href")

            response = get_request_avoid_rate_limit(course_tournaments_url)
            soup = BeautifulSoup(response.content, "html.parser")
            tree: HtmlElement = html.fromstring(str(soup))
            sanctioned_events: list[HtmlElement] = tree.xpath(dgscene_sanctioned_event_xpath.format(year=year))
            
            event_urls = [event.get("href") for event in sanctioned_events]
            events = []
        except Exception as e:
            logger.info(f"Error scraping course {course_id}: {str(e).splitlines()[0]}")
            return []

        for event_url in event_urls:
            try:
                # request the dgscene event page
                response = get_request_avoid_rate_limit(event_url)
                soup = BeautifulSoup(response.content, "html.parser")
                tree: HtmlElement = html.fromstring(str(soup))
                pdga_url_elements: list[HtmlElement] = tree.xpath(dgscene_pdga_event_page_xpath)

                if pdga_url_elements == []:
                    raise Exception(f"No PDGA results found")
                else:
                    pdga_url_element = pdga_url_elements[0]
                    pdga_url: str = pdga_url_element.get("href")

                    # request the pdga event page to get date
                    response = get_request_avoid_rate_limit(pdga_url)
                    soup = BeautifulSoup(response.content, "html.parser")
                    tree: HtmlElement = html.fromstring(str(soup))
                    date_element: HtmlElement = tree.xpath(pdga_event_page_date_xpath)[0]
                    date_str: str = date_element.text_content().split(": ")[-1].split(" to ")[-1]

                    for month, num in Consts.month_map.items():
                        date_str = date_str.replace(month, num)
                    date = datetime.strptime(date_str, "%d-%m-%Y")

                    # an event ending today may have partial results, which would never be refreshed
                    if date.date() >= datetime.now().date():
                        raise Exception(f"Event not finished ({date.date()})")

                    # get event id from pdga url
                    event_id = int(pdga_url.replace(pdga_event_page_base_url, ""))
                    event = Event(event_id=event_id, course_id=course_id, date=date)
                    events.append(event)

            except Exception as e:
                logger.info(f"Error scraping event {event_url.split('/')[-1]}: {str(e).splitlines()[0]}")

        return events

    def get_ratings_pdgalive(self, event_id: int) -> list[Round]:
        """
        Fetches every round of an event from the JSON API behind PDGA Live. Returns one Round per
        division, round and layout, since players in one division can play different layouts.
        """
        rating_data = []

        try:
            response = get_request_avoid_rate_limit(f"{self.pdgalive_api_url}_event?TournID={event_id}")
            event = response.json()["data"]
            divisions = [x["Division"] for x in event["Divisions"]]
            # numbered rounds only, playoffs and finals are excluded
            round_numbers = [
                x["Number"] for x in event["RoundsList"].values()
                if x["LabelAbbreviated"].startswith("Rd")
            ]
        except Exception as e:
            logger.info(f"Error scraping event {event_id} - {e!r}")
            return []

        for division, round_number in product(divisions, round_numbers):
            try:
                url = f"{self.pdgalive_api_url}_round?TournID={event_id}&Division={division}&Round={round_number}"
                data = get_request_avoid_rate_limit(url).json()["data"]
                # divisions split into pools are returned as a list with one entry per pool
                pools = data if isinstance(data, list) else [data]
                layouts = {x["LayoutID"]: x for pool in pools for x in pool["layouts"]}
                players = [x for pool in pools for x in pool["scores"]]
            except Exception as e:
                logger.info(f"Error scraping round {event_id}, {division}, {round_number} - {e!r}")
                continue

            for layout_id, layout_data in layouts.items():
                try:
                    layout_players = [x for x in players if x["LayoutID"] == layout_id]
                    rating_data.append(
                        self.build_round(event_id, round_number, layout_data, layout_players)
                    )
                except Exception as e:
                    logger.info(f"Error scraping round {event_id}, {division}, {round_number} - {e!r}")

        return rating_data

    def build_round(self, event_id: int, round_number: int, layout_data: dict, players: list[dict]) -> Round:
        num_holes = layout_data["Holes"]
        holes = sorted(layout_data["Detail"], key=lambda x: x["Ordinal"])
        pars = [x["Par"] or 3 for x in holes]
        distances = [x["Length"] or 0 for x in holes]

        scores: list[Score] = []
        for player in players:
            # DNFs and players without a round rating cannot be used to derive ratings
            if not player["Completed"] or not player["RoundRating"]:
                continue
            hole_scores = [x or "-1" for x in player["HoleScores"]]
            if len(hole_scores) != num_holes:
                hole_scores = ["-1"] * num_holes
            scores.append(Score(
                rating=player["RoundRating"],
                score=player["RoundtoPar"],
                hole_scores=", ".join(hole_scores),
            ))
        if len(scores) <= 1:
            raise ValueError(f"Not enough rated players ({len(scores)})")

        # interpolate between the best and worst scores
        scores.sort(key=lambda x: x.score)
        first = scores[0]
        last = scores[-1]
        if first.score == last.score:
            raise ValueError("All players have the same score")
        stroke_value = (first.rating - last.rating) / (last.score - first.score)
        par_rating = int(last.rating + last.score * stroke_value)

        return Round(
            round_number=round_number,
            num_players=len(players),
            high_rating=first.rating,
            low_rating=last.rating,
            par_rating=par_rating,
            stroke_value=stroke_value,
            event_id=event_id,
            layout=Layout(
                layout_name=layout_data["Name"],
                num_holes=num_holes,
                pars=", ".join(str(x) for x in pars),
                distances=", ".join(str(x) for x in distances),
                total_par=sum(pars),
                total_distance=sum(distances),
            ),
            scores=scores,
        )
