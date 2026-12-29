import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import InventoryWorkspace from '../InventoryWorkspace';
import ReceiptDesk from '../ReceiptDesk';

// Pretend the browser text reader is unavailable, which is when manual review matters most.
vi.mock('tesseract.js',()=>({createWorker:async()=>{throw new Error('OCR unavailable');}}));

const food={id:10,name:'Spinach',category:'Produce',subcategory:'Vegetables',dietary_type:'veg' as const,qty:5,unit:'bunch',place:'Fridge',days:1,bought:'Today',price:50,state:'urgent' as const};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

describe('household food flows',()=>{
 it('records a partial use and preserves the remaining inventory',async()=>{
  const user=userEvent.setup();const onChange=vi.fn();
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({remaining:3,item:{...food,quantity:3,freshness:{days_remaining:1}}})}));
  render(<InventoryWorkspace token="test-token" foods={[food]} onChange={onChange} onAdd={()=>{}}/>);
  await user.click(screen.getByTitle('Record some as finished'));
  const amount=screen.getByLabelText('Amount used');await user.clear(amount);await user.type(amount,'2');
  await user.click(screen.getByRole('button',{name:'Record use'}));
  await waitFor(()=>expect(onChange).toHaveBeenCalledWith([expect.objectContaining({id:10,qty:3})]));
 });

 it('keeps receipt items in review until the user confirms them',async()=>{
  const user=userEvent.setup();const fetchMock=vi.fn()
   .mockResolvedValueOnce({ok:true,json:async()=>({id:7,status:'manual_review',ocr_text:'',suggested_items:[],message:'Manual review required.'})})
   .mockResolvedValueOnce({ok:true,json:async()=>({added_items:1,message:'Added after review.'})});
  vi.stubGlobal('fetch',fetchMock);
  render(<ReceiptDesk token="test-token" onDone={()=>{}}/>);
  const file=new File(['receipt image'],'receipt.png',{type:'image/png'});
  await user.selectOptions(screen.getByLabelText('What are you scanning?'),'receipt');
  await user.upload(screen.getByLabelText('Food, receipt, or shopping list photo'),file);
  await user.click(screen.getByRole('button',{name:'Scan photo'}));
  await screen.findByText('Receipt added for manual entry because no text could be read.');
  await user.click(screen.getByRole('button',{name:/Add item manually/i}));
  await user.type(screen.getByPlaceholderText('Food name'),'Curd');
  await user.click(screen.getByRole('button',{name:'Confirm 1 items'}));
  await waitFor(()=>expect(fetchMock).toHaveBeenCalledTimes(2));
  const confirmation=JSON.parse(fetchMock.mock.calls[1][1].body as string);
  expect(confirmation.items[0].name).toBe('Curd');
 });
});
