import {fireEvent,screen,within} from "@testing-library/react";

export function openReport(name:string|RegExp){
 const trigger=screen.getByRole("button",{name});
 fireEvent.click(trigger);
 const dialog=trigger.parentElement?.querySelector<HTMLDialogElement>(":scope > dialog[open]");
 if(!dialog)throw new Error("Expected the requested report to open");
 return within(dialog);
}

export function chooseValue(label:string,value:string){
 const groups=screen.queryAllByRole("group",{name:label});
 const group=groups.length?within(groups[0]):openReport(new RegExp("^"+label.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+":"));
 const option=group.getAllByRole<HTMLButtonElement>("button").find(button=>button.value===value);
 if(!option)throw new Error("Choice unavailable for "+label);
 fireEvent.click(option);
}
